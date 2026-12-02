"""Shared logic for every LLM-backed engine.

An engine only has to implement `_complete()`: send a system prompt plus text/image parts, return the
reply text and report token usage. Everything else (what to ask, how to validate the reply, how the
rubric marks are fitted) lives here, so Claude, Gemini and local models behave identically.

Replies are never trusted: every field is validated and coerced, bad JSON gets one retry, and weaker or
cheaper models that ignore the format end in a clear error (the teacher sees the question as flagged).
"""
from __future__ import annotations

import json
import re

from ..rubric import normalize_criteria
from . import prompts as P
from .documents import jpeg_bytes
from .types import ProviderError, QuestionSpec, RawCriterionGrade, RawGrade, TranscribedAnswer

MAX_SYLLABUS_CHARS = 400_000
MAX_IMAGES = 60
BAD_FORMAT = "The AI answered in an unexpected format. Please retry; nothing was marked from that reply."


def _loads(text: str) -> dict:
    text = (text or "").strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)  # models sometimes wrap JSON in a code fence
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", text, re.S)
        try:
            data = json.loads(m.group(0)) if m else None
        except json.JSONDecodeError:
            data = None
    if not isinstance(data, dict):
        raise ProviderError(BAD_FORMAT)
    return data


def _items(data: dict, key: str) -> list[dict]:
    v = data.get(key)
    if not isinstance(v, list):
        raise ProviderError(BAD_FORMAT)
    return [x for x in v if isinstance(x, dict)]


def _num(v, default: float = 0.0) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        m = re.search(r"-?\d+(?:\.\d+)?", str(v or ""))
        return float(m.group(0)) if m else default


def _s(v) -> str:
    return "" if v is None else str(v).strip()


def _key(number: str) -> str:
    return _s(number).lower().lstrip("q").strip(" .)")


class LLMProvider:
    can_read_handwriting = True
    name = "llm"
    model = ""

    # -- to implement ------------------------------------------------------------------
    def _complete(self, system: str, parts: list[dict], schema: dict, max_tokens: int) -> str:
        """parts: {"type":"text","text":str} or {"type":"image","jpeg":bytes}. Must call usage.record()."""
        raise NotImplementedError

    # -- shared ------------------------------------------------------------------------
    def _call(self, system: str, parts: list[dict], schema: dict, max_tokens: int = 16000) -> dict:
        try:
            return _loads(self._complete(system, parts, schema, max_tokens))
        except ProviderError as exc:
            if str(exc) != BAD_FORMAT:
                raise
        retry = parts + [{"type": "text", "text": "Your previous reply was not valid JSON. Reply again with ONLY the JSON object."}]
        return _loads(self._complete(system, retry, schema, max_tokens))

    @staticmethod
    def _image(png: bytes) -> dict:
        return {"type": "image", "jpeg": jpeg_bytes(png)}

    def _doc_parts(self, label: str, text: str, images: list[bytes]) -> list[dict]:
        parts: list[dict] = []
        if text.strip():
            parts.append({"type": "text", "text": f"<{label}>\n{text[:MAX_SYLLABUS_CHARS]}\n</{label}>"})
        elif images:
            parts.append({"type": "text", "text": f"The {label} follows as page images."})
            for i, img in enumerate(images[:MAX_IMAGES], 1):
                parts += [{"type": "text", "text": f"{label} page {i}:"}, self._image(img)]
        return parts

    # -- question paper ----------------------------------------------------------------
    def analyse_paper(self, qp_text, qp_images, syllabus_text) -> list[QuestionSpec]:
        parts = self._doc_parts("question_paper", qp_text, qp_images)
        if not parts:
            raise ProviderError("No question paper content to read.")
        parts.append({"type": "text", "text": "List every question with its number, text and maximum marks."})
        data = self._call(P.SYS_PAPER, parts, P.SCHEMA_QUESTIONS)
        out = [QuestionSpec(_s(q.get("number")), _s(q.get("text")), max(_num(q.get("max_marks")), 0.0))
               for q in _items(data, "questions") if _s(q.get("number")) and _s(q.get("text"))]
        if not out:
            raise ProviderError("No questions were found in the question paper.")
        return out

    # -- rubric ------------------------------------------------------------------------
    def _rubric_call(self, system, questions, doc_label, doc_text, doc_images) -> dict[str, list[dict]]:
        listing = "\n".join(f"Q{q.number} [{q.max_marks:g} marks]: {q.text}" for q in questions)
        parts = self._doc_parts(doc_label, doc_text, doc_images)
        parts.append({"type": "text", "text": f"<questions>\n{listing}\n</questions>\nProduce the rubric for every question."})
        data = self._call(system, parts, P.SCHEMA_RUBRIC)
        by_num = {}
        for q in _items(data, "questions"):
            crits = q.get("criteria")
            if isinstance(crits, list):
                by_num[_key(q.get("number"))] = [
                    {**c, "marks": _num(c.get("marks"))} for c in crits if isinstance(c, dict)]
        out: dict[str, list[dict]] = {}
        for q in questions:
            raw = by_num.get(_key(q.number))
            if raw:
                out[q.number] = normalize_criteria(raw, q.max_marks)
        missing = [q.number for q in questions if q.number not in out]
        if missing:
            raise ProviderError(f"The AI did not return a rubric for question(s): {', '.join(missing)}.")
        return out

    def generate_rubric(self, questions, syllabus_text, syllabus_images):
        if not syllabus_text.strip() and not syllabus_images:
            raise ProviderError("Upload the syllabus first; the rubric is built from the question paper and the syllabus.")
        return self._rubric_call(P.SYS_RUBRIC, questions, "syllabus", syllabus_text, syllabus_images)

    def structure_rubric(self, questions, doc_text, doc_images):
        return self._rubric_call(P.SYS_STRUCTURE, questions, "marking_scheme", doc_text, doc_images)

    # -- handwriting -------------------------------------------------------------------
    def transcribe(self, pages, questions) -> list[TranscribedAnswer]:
        if not pages:
            return [TranscribedAnswer(q.number, False, "", 0.0) for q in questions]
        listing = "\n".join(f"Q{q.number}: {q.text}" for q in questions)
        parts: list[dict] = [{"type": "text", "text": f"<questions>\n{listing}\n</questions>\nThe answer sheet pages follow in order."}]
        for i, img in enumerate(pages[:MAX_IMAGES], 1):
            parts += [{"type": "text", "text": f"Page {i}:"}, self._image(img)]
        parts.append({"type": "text", "text": "Transcribe the answer to every listed question."})
        data = self._call(P.SYS_TRANSCRIBE, parts, P.SCHEMA_TRANSCRIPT)
        found = {_key(a.get("question_number")): a for a in _items(data, "answers")}
        out = []
        for q in questions:
            a = found.get(_key(q.number))
            if a is None:
                out.append(TranscribedAnswer(q.number, False, "", 0.0))
            else:
                text = _s(a.get("text"))
                out.append(TranscribedAnswer(q.number, bool(a.get("found", bool(text))) and bool(text),
                                             text, min(max(_num(a.get("confidence"), 0.0), 0.0), 1.0)))
        return out

    def read_text(self, png: bytes) -> tuple[str, float]:
        """One page, transcribed verbatim: (text with markers, the reader's own confidence)."""
        data = self._call(P.SYS_READ, [{"type": "text", "text": "Transcribe this page."}, self._image(png)], P.SCHEMA_READ)
        return _s(data.get("text")), min(max(_num(data.get("confidence"), 0.0), 0.0), 1.0)

    # -- grading -----------------------------------------------------------------------
    def grade(self, question, criteria, answer_text) -> RawGrade:
        rubric = "\n".join(
            f"- id={c['id']} | {c['label']} | {c['marks']:g} marks | {c['description']}"
            + (f" | ideas: {'; '.join(c['concepts'])}" if c.get("concepts") else "")
            + (f" | typical terms: {', '.join(c['keywords'])}" if c.get("keywords") else "")
            for c in criteria
        )
        prompt = (
            f"<question marks=\"{question.max_marks:g}\">{question.text}</question>\n"
            f"<rubric>\n{rubric}\n</rubric>\n"
            f"<student_answer>\n{answer_text}\n</student_answer>\n"
            "Mark every criterion in the rubric."
        )
        data = self._call(P.SYS_GRADE, [{"type": "text", "text": prompt}], P.SCHEMA_GRADE, max_tokens=8000)
        graded = []
        for c in _items(data, "criteria"):
            status = _s(c.get("status")).lower()
            graded.append(RawCriterionGrade(
                id=_s(c.get("id")), awarded=_num(c.get("awarded")),
                status=status if status in ("full", "partial", "missing") else "partial",
                evidence=_s(c.get("evidence")), reasoning=_s(c.get("reasoning")),
                confidence=min(max(_num(c.get("confidence"), 0.5), 0.0), 1.0)))
        return RawGrade(criteria=graded, comment=_s(data.get("comment")))
