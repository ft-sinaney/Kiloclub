"""Evaluation pipeline for one answer sheet.

pages -> preprocess/quality -> transcribe (or teacher-typed text) -> per-question safety check
-> grade against the APPROVED rubric -> guardrails -> store as suggestions for the teacher.

Nothing here finalises marks. A teacher verifies each question (status 'verified').
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from . import config
from .ai import resolve_provider, usage
from .ai.documents import preprocess_page
from .ai.grading import decide_flags, finalize_grade
from .ai import readers
from .ai.textutil import split_answers_by_question
from .ai.types import Provider, ProviderError, QuestionSpec, TranscribedAnswer
from .db import SessionLocal
from .files import read_file, sheet_dir, write_file
from .models import Answer, AnswerSheet, Exam, Question

log = logging.getLogger("cograde.evaluator")


def _spec(q: Question) -> QuestionSpec:
    return QuestionSpec(q.number, q.text, q.max_marks)


def grade_answer(db: Session, provider: Provider, exam: Exam, answer: Answer, question: Question, ocr_flags: list[str]) -> None:
    """Fill the AI fields of `answer` from its current transcript. Never touches teacher decisions."""
    answer.ai_marks, answer.ai_breakdown, answer.ai_confidence, answer.ai_comment = None, [], None, ""
    answer.graded_rubric_version = exam.rubric_version
    if ocr_flags:
        answer.status, answer.flag_reasons = "flagged", ocr_flags
        return
    try:
        raw = provider.grade(_spec(question), question.rubric, answer.transcript)
    except ProviderError as exc:
        answer.status, answer.flag_reasons = "flagged", [f"AI grading failed: {exc}"]
        return
    result = finalize_grade(raw, question.rubric, question.max_marks, answer.transcript)
    answer.ai_marks = result["marks"]
    answer.ai_breakdown = result["breakdown"]
    answer.ai_confidence = result["confidence"]
    answer.ai_comment = result["comment"]
    answer.flag_reasons = result["review_reasons"]  # non-empty = "review recommended"
    answer.status = "ai_scored"


def _transcripts(sheet: AnswerSheet, exam: Exam, provider: Provider, processed: list[bytes], reader) -> tuple[dict[str, TranscribedAnswer], str, str]:
    """-> (answers by question number, source, why nothing could be matched, if so)."""
    specs = [_spec(q) for q in exam.questions]
    if sheet.typed_text.strip():
        parts = split_answers_by_question(sheet.typed_text, [q.number for q in exam.questions])
        return {n: TranscribedAnswer(n, bool(t.strip()), t, 1.0) for n, t in parts.items()}, "typed", ""
    if processed and reader is not None:                       # a free reader on this server (Tesseract, TrOCR)
        reading = readers.read_pages(reader, processed)
        sheet.ocr_text = reading.plain
        answers = readers.answers_from_reading(reading, specs)
        note = ""
        if reading.lines and not readers.has_question_numbers(reading, specs):
            note = "The reader found text but no question numbers (like Q1 or 2.), so it could not tell which answer is which. The raw reading is shown below the scan."
        elif not reading.lines:
            note = "The reader found no text on these pages."
        return answers, "handwriting", note
    if processed and provider.can_read_handwriting:
        return {t.question_number: t for t in provider.transcribe(processed, specs)}, "handwriting", ""
    return {q.number: TranscribedAnswer(q.number, False, "", 0.0) for q in exam.questions}, "none", ""


def evaluate_sheet(sheet_id: int) -> None:
    """Background job. Opens its own DB session; token usage is recorded on the sheet.
    The engine is the one for the examiner who uploaded the sheet (their own key, else the camp default)."""
    with usage.track() as used:
        provider = _evaluate_sheet(sheet_id)
    if used.calls and provider is not None:
        db = SessionLocal()
        try:
            sheet = db.get(AnswerSheet, sheet_id)
            if sheet is not None:
                sheet.usage = usage.merge(sheet.usage, used, getattr(provider, "model", "") or "", getattr(provider, "price", None))
                db.commit()
        finally:
            db.close()


def _evaluate_sheet(sheet_id: int):
    db = SessionLocal()
    try:
        sheet = db.get(AnswerSheet, sheet_id)
        if sheet is None:
            return None
        exam = sheet.exam
        provider = resolve_provider(db, sheet.uploader)
        reader = readers.get_reader(readers.current_choice(db))
        sheet.status, sheet.error = "evaluating", ""
        sheet.engine = provider.name if reader is None else f"{provider.name} · reads with {reader.name}"
        db.commit()

        # 1. preprocess pages (and keep the cleaned copy alongside the original)
        processed, quality = [], []
        for i, name in enumerate(sheet.pages, start=1):
            png, q = preprocess_page(read_file(sheet_dir(exam.id, sheet.id) / name))
            write_file(sheet_dir(exam.id, sheet.id) / f"proc_{name}", png)
            processed.append(png)
            quality.append({"page": i, **q})
        sheet.page_quality = quality
        db.commit()

        # 2. read the answers
        transcripts, source, why_unmatched = _transcripts(sheet, exam, provider, processed, reader)
        worst = min((q["score"] for q in quality), default=1.0)
        page_issues = []
        if source == "handwriting" and worst < config.MIN_PAGE_QUALITY:
            bad = [str(q["page"]) for q in quality if q["score"] < config.MIN_PAGE_QUALITY]
            page_issues = [f"page {', '.join(bad)} is very poor quality"]

        existing = {a.question_id: a for a in sheet.answers}
        for question in exam.questions:
            answer = existing.get(question.id)
            if answer is not None and answer.status == "verified":
                continue  # a teacher already decided this one; never overwrite
            if answer is None:
                answer = Answer(sheet_id=sheet.id, question_id=question.id)
                db.add(answer)
            t = transcripts.get(question.number) or TranscribedAnswer(question.number, False, "", 0.0)
            answer.transcript = t.text
            answer.source = source if t.found else (source if source != "none" else "")
            answer.ocr_confidence = t.confidence if source == "handwriting" else (1.0 if t.found else None)
            answer.attempted = t.found
            flags = decide_flags(t.text, answer.ocr_confidence, t.found, page_issues if t.found else None)
            if source == "none" and not t.found:
                flags = ["Nothing can read handwriting yet. Type this answer in, or choose a handwriting reader or add an AI key under AI engine."]
            elif why_unmatched and not t.found:
                flags = [why_unmatched]
            answer.final_marks = None
            grade_answer(db, provider, exam, answer, question, flags)
            db.commit()

        sheet.status, sheet.evaluated_at = "evaluated", datetime.now(timezone.utc)
        db.commit()
        return provider
    except ProviderError as exc:
        db.rollback()
        sheet = db.get(AnswerSheet, sheet_id)
        if sheet:
            sheet.status, sheet.error = "error", str(exc)
            db.commit()
    except Exception as exc:  # never leave a sheet stuck in 'evaluating'
        log.exception("evaluation failed for sheet %s", sheet_id)
        db.rollback()
        sheet = db.get(AnswerSheet, sheet_id)
        if sheet:
            sheet.status, sheet.error = "error", f"Unexpected error: {exc}"
            db.commit()
    finally:
        db.close()
