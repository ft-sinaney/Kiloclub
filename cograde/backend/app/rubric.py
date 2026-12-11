"""Rubric validation and parsing of teacher-supplied rubric files (JSON / CSV)."""
from __future__ import annotations

import csv
import io
import json

from .ai.textutil import round_half, split_marks
from .ai.types import ProviderError

CSV_TEMPLATE = (
    "question_no,criterion,description,marks,keywords\n"
    "1,Definition,States what an operating system is,1,\"operating system; resource manager\"\n"
    "1,Core functions,Explains process memory file and device management,2,\"process; memory; file; device\"\n"
)


def normalize_criteria(raw: list[dict], max_marks: float, fit: bool = True) -> list[dict]:
    """Clean AI/teacher criteria: stable ids, 0.5-step marks. With fit=True the total is forced to max_marks;
    with fit=False (teacher edits) the numbers are kept and rubric_problems() reports any mismatch."""
    crits = []
    for i, c in enumerate(raw, start=1):
        label = str(c.get("label") or c.get("criterion") or f"Point {i}").strip()
        crits.append({
            "id": str(c.get("id") or f"c{i}"),
            "label": label,
            "description": str(c.get("description") or label).strip(),
            "marks": max(round_half(float(c.get("marks") or 0)), 0.0),
            "concepts": [str(x).strip() for x in (c.get("concepts") or []) if str(x).strip()],
            "keywords": [str(x).strip() for x in (c.get("keywords") or []) if str(x).strip()],
        })
        if c.get("visual") is not None:   # the chief's own decision that this criterion is a drawing a person must mark
            crits[-1]["visual"] = bool(c["visual"])
    if not crits or not fit:
        return crits
    total = sum(c["marks"] for c in crits)
    if abs(total - max_marks) > 1e-9:
        if total <= 0:
            for c, m in zip(crits, split_marks(max_marks, len(crits))):
                c["marks"] = m
        else:  # rescale proportionally, then fix rounding drift on the largest criterion
            for c in crits:
                c["marks"] = round_half(c["marks"] * max_marks / total)
            drift = round(max_marks - sum(c["marks"] for c in crits), 6)
            max(crits, key=lambda c: c["marks"])["marks"] = max(
                0.0, max(crits, key=lambda c: c["marks"])["marks"] + drift
            )
    return crits


def rubric_problems(questions) -> list[str]:
    """Reasons a rubric cannot be approved yet. Empty list = ready."""
    problems = []
    for q in questions:
        if q.max_marks <= 0:
            problems.append(f"Q{q.number}: maximum marks must be above 0.")
            continue
        if not q.rubric:
            problems.append(f"Q{q.number}: no rubric criteria.")
            continue
        total = round(sum(float(c["marks"]) for c in q.rubric), 6)
        if abs(total - q.max_marks) > 1e-9:
            problems.append(f"Q{q.number}: criteria add up to {total:g}, but the question is worth {q.max_marks:g}.")
        if any(float(c["marks"]) <= 0 for c in q.rubric):
            problems.append(f"Q{q.number}: every criterion needs marks above 0.")
    if not questions:
        problems.append("The exam has no questions yet.")
    return problems


def _split_list(value: str) -> list[str]:
    return [p.strip() for p in str(value or "").replace("|", ";").replace(",", ";").split(";") if p.strip()]


def parse_rubric_json(data: bytes) -> dict[str, list[dict]]:
    try:
        obj = json.loads(data.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ProviderError(f"Rubric JSON could not be read: {exc}") from exc
    items = obj.get("questions") if isinstance(obj, dict) else obj
    if not isinstance(items, list):
        raise ProviderError('Rubric JSON must be {"questions": [{"number": "1", "criteria": [...]}]}.')
    out: dict[str, list[dict]] = {}
    for item in items:
        try:
            out[str(item["number"]).strip().lower().lstrip("q")] = list(item["criteria"])
        except (KeyError, TypeError) as exc:
            raise ProviderError("Each rubric entry needs a 'number' and a list of 'criteria'.") from exc
    return out


def parse_rubric_csv(data: bytes) -> dict[str, list[dict]]:
    reader = csv.DictReader(io.StringIO(data.decode("utf-8-sig", errors="replace")))
    cols = {(c or "").strip().lower(): c for c in (reader.fieldnames or [])}
    need = ("question_no", "criterion", "marks")
    if any(n not in cols for n in need):
        raise ProviderError("Rubric CSV needs the columns: question_no, criterion, description, marks, keywords.")
    out: dict[str, list[dict]] = {}
    for row in reader:
        num = str(row[cols["question_no"]]).strip().lower().lstrip("q")
        if not num:
            continue
        try:
            marks = float(row[cols["marks"]])
        except (TypeError, ValueError) as exc:
            raise ProviderError(f"Marks '{row[cols['marks']]}' for Q{num} is not a number.") from exc
        out.setdefault(num, []).append({
            "label": row[cols["criterion"]],
            "description": row.get(cols.get("description", ""), "") or row[cols["criterion"]],
            "marks": marks,
            "keywords": _split_list(row.get(cols.get("keywords", ""), "")),
        })
    return out
