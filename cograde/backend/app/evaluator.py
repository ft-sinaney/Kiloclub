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
from .ai.documents import detect_drawings
from .ai.grading import decide_flags, drawing_rows, finalize_grade, split_drawing_criteria
from .ai import readers
from .ai.textutil import has_drawing, hide_drawing_notes, split_answers_by_question
from .ai.types import Provider, ProviderError, QuestionSpec, TranscribedAnswer
from .db import SessionLocal
from .files import read_file, sheet_dir, write_file
from .models import Answer, AnswerSheet, Exam, Question

log = logging.getLogger("cograde.evaluator")


def _spec(q: Question) -> QuestionSpec:
    return QuestionSpec(q.number, q.text, q.max_marks)


def grade_answer(db: Session, provider: Provider, exam: Exam, answer: Answer, question: Question, ocr_flags: list[str]) -> None:
    """Fill the AI fields of `answer` from its current transcript. Never touches teacher decisions.

    Criteria that ask for a drawing are never sent to the AI: a person marks them. The AI's suggestion then covers
    the written part only, and the answer carries a plain note saying so."""
    answer.ai_marks, answer.ai_breakdown, answer.ai_confidence, answer.ai_comment = None, [], None, ""
    answer.graded_rubric_version = exam.rubric_version
    text_crit, drawn = split_drawing_criteria(question.rubric)
    drawn_max = sum(float(c["marks"]) for c in drawn)
    if drawn and not text_crit:        # the whole question is a drawing: nothing for the AI to mark
        answer.status = "flagged"
        answer.ai_breakdown = drawing_rows(drawn)
        answer.flag_reasons = [f"This question is marked on a drawing ({drawn_max:g} marks). The AI does not mark drawings: "
                               "look at the scan and mark it yourself."]
        return
    if ocr_flags:
        answer.status, answer.flag_reasons = "flagged", ocr_flags
        return
    text_max = float(question.max_marks) - drawn_max
    spec = QuestionSpec(question.number, question.text, text_max)
    shown = hide_drawing_notes(answer.transcript)
    try:
        raw = provider.grade(spec, text_crit, shown)
    except ProviderError as exc:
        answer.status, answer.flag_reasons = "flagged", [f"AI grading failed: {exc}"]
        return
    result = finalize_grade(raw, text_crit, text_max, shown)
    answer.ai_marks = result["marks"]
    answer.ai_breakdown = result["breakdown"] + drawing_rows(drawn)
    answer.ai_confidence = result["confidence"]
    answer.ai_comment = result["comment"]
    reasons = result["review_reasons"]
    if drawn:
        reasons.append(f"The suggested marks cover the written part only ({text_max:g} of {question.max_marks:g}). "
                       f"The drawing is worth {drawn_max:g}: look at the scan and add those marks yourself.")
    elif has_drawing(answer.transcript):
        reasons.append("This answer includes a drawing. The AI read the written part only: check the scan in case "
                       "the drawing earns or loses marks.")
    answer.flag_reasons = reasons  # non-empty = "review recommended"
    answer.status = "ai_scored"


def _transcripts(sheet: AnswerSheet, exam: Exam, provider: Provider, processed: list[bytes], reader, drawings=None) -> tuple[dict[str, TranscribedAnswer], str, str]:
    """-> (answers by question number, source, why nothing could be matched, if so)."""
    specs = [_spec(q) for q in exam.questions]
    if sheet.typed_text.strip():
        parts = split_answers_by_question(sheet.typed_text, [q.number for q in exam.questions])
        return {n: TranscribedAnswer(n, bool(t.strip()), t, 1.0) for n, t in parts.items()}, "typed", ""
    if processed and reader is not None:                       # a free reader on this server (Tesseract, TrOCR)
        reading = readers.read_pages(reader, processed, drawings)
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
        processed, quality, drawings = [], [], []
        for i, name in enumerate(sheet.pages, start=1):
            png, q = preprocess_page(read_file(sheet_dir(exam.id, sheet.id) / name))
            write_file(sheet_dir(exam.id, sheet.id) / f"proc_{name}", png)
            boxes, (pw, ph) = detect_drawings(png)
            processed.append(png)
            drawings.append(boxes)
            # drawing regions are kept as fractions of the cleaned page so the review screen can outline them at any size
            quality.append({"page": i, **q, "drawings": [[round(x0 / pw, 4), round(y0 / ph, 4), round(x1 / pw, 4), round(y1 / ph, 4)]
                                                          for x0, y0, x1, y1 in boxes]})
        sheet.page_quality = quality
        db.commit()

        # 2. read the answers
        transcripts, source, why_unmatched = _transcripts(sheet, exam, provider, processed, reader, drawings)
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
