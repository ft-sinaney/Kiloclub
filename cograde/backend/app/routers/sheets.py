"""Answer sheets: upload, evaluate, teacher review, results."""
from __future__ import annotations

import csv
import io
import re
from datetime import datetime, timezone
from pathlib import PurePath

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Response, UploadFile, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .. import config
from ..access import (
    exam_caps, exam_role, get_exam_for, require_role, require_sheet_chief, require_sheet_editor, require_sheet_read,
    require_sheet_valuer, require_valuer, sheet_caps, valuer_scope, visible_exam_filter,
)
from ..ai import resolve_provider, usage
from ..ai.documents import load_upload
from ..ai.textutil import round_half
from ..ai.types import ProviderError
from ..db import get_db
from ..evaluator import evaluate_sheet, grade_answer
from ..files import read_file, sheet_dir, write_file
from ..models import CAMP_CHIEF, ROLE_ADMIN, ROLE_CHAIRMAN, Answer, AnswerSheet, Department, Exam, User
from ..security import current_user
from ..serializers import answer_out, exam_out, sheet_out, sheet_totals
from .exams import _read_uploads, audit, exam_view
from .org import admin_summary

router = APIRouter(prefix="/api", tags=["sheets"])


def _require_approved(exam: Exam) -> None:
    if exam.status != "rubric_approved":
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "The rubric must be approved before answer sheets can be uploaded or marked.",
        )


_MODES = {"read": require_sheet_read, "valuer": require_sheet_valuer, "chief": require_sheet_chief, "editor": require_sheet_editor}


def _sheet(db: Session, user: User, sheet_id: int, mode: str = "read") -> AnswerSheet:
    """mode: read (anyone allowed to see it), valuer (the additional who owns it), chief (a chief responsible for it)."""
    sheet = db.get(AnswerSheet, sheet_id)
    if sheet is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Answer sheet not found")
    _MODES[mode](db, user, sheet)
    return sheet


def _answer(db: Session, user: User, answer_id: int, mode: str = "read") -> Answer:
    answer = db.get(Answer, answer_id)
    if answer is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Answer not found")
    _MODES[mode](db, user, answer.sheet)
    return answer


def _valuer_exam(db: Session, user: User, exam_id: int) -> Exam:
    exam = get_exam_for(db, user, exam_id)
    require_valuer(user, exam)
    return exam


def _create_sheet(db: Session, user: User, exam: Exam, roll_no: str, name: str, typed: str, uploads: list[tuple[str, bytes]]) -> AnswerSheet:
    roll_no = roll_no.strip()
    if not roll_no:
        raise HTTPException(422, "Roll number is required")
    if not uploads and not typed.strip():
        raise HTTPException(422, "Upload the answer sheet (PDF or photos) or type the answers.")
    pages: list[bytes] = []
    texts: list[str] = []
    try:
        for fname, data in uploads:
            doc = load_upload(fname, data)
            pages += doc.pages
            # A PDF with a real text layer is a typed document, not handwriting: use its text directly.
            if doc.has_text_layer and doc.text.strip():
                texts.append(doc.text)
    except ProviderError as exc:
        raise HTTPException(422, str(exc))
    typed_all = "\n".join(t for t in [typed.strip(), *texts] if t)
    sheet = AnswerSheet(exam_id=exam.id, roll_no=roll_no, student_name=name.strip(), uploaded_by=user.id,
                        typed_text=typed_all, status="queued")
    db.add(sheet)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, f"Roll number {roll_no} already has a sheet in this exam. Open it to re-evaluate.")
    names = []
    for i, png in enumerate(pages, start=1):
        fname = f"page_{i}.png"
        write_file(sheet_dir(exam.id, sheet.id) / fname, png)
        names.append(fname)
    sheet.pages = names
    audit(db, user, "sheet.upload", f"sheet:{sheet.id}", roll_no=roll_no, pages=len(names))
    return sheet


@router.get("/exams/{exam_id}/sheets")
def list_sheets(exam_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    exam = get_exam_for(db, user, exam_id)
    scope = valuer_scope(db, user, exam)
    sheets = sorted((s for s in exam.sheets if scope is None or s.uploaded_by in scope), key=lambda s: s.roll_no)
    return [sheet_out(s, exam) for s in sheets]


@router.post("/exams/{exam_id}/sheets", status_code=201)
async def upload_sheet(
    exam_id: int, background: BackgroundTasks, roll_no: str = Form(...), student_name: str = Form(""), typed_text: str = Form(""),
    files: list[UploadFile] | None = File(None), user: User = Depends(current_user), db: Session = Depends(get_db),
):
    exam = _valuer_exam(db, user, exam_id)
    _require_approved(exam)
    sheet = _create_sheet(db, user, exam, roll_no, student_name, typed_text, await _read_uploads(files))
    db.commit()
    background.add_task(evaluate_sheet, sheet.id)
    return sheet_out(sheet, exam)


@router.post("/exams/{exam_id}/sheets/batch", status_code=201)
async def upload_batch(
    exam_id: int, background: BackgroundTasks, files: list[UploadFile] = File(...),
    user: User = Depends(current_user), db: Session = Depends(get_db),
):
    """One file per student. The roll number is the file name without its extension (e.g. 21BCA017.pdf)."""
    exam = _valuer_exam(db, user, exam_id)
    _require_approved(exam)
    created, failed = [], []
    for fname, data in await _read_uploads(files):
        roll = re.sub(r"[^A-Za-z0-9_.\-/ ]", "", PurePath(fname).stem).strip()
        try:
            sheet = _create_sheet(db, user, exam, roll, "", "", [(fname, data)])
            db.commit()
            background.add_task(evaluate_sheet, sheet.id)
            created.append(sheet_out(sheet, exam))
        except HTTPException as exc:
            db.rollback()
            failed.append({"file": fname, "reason": exc.detail})
    return {"created": created, "failed": failed}


@router.get("/sheets/{sheet_id}")
def get_sheet(sheet_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    sheet = _sheet(db, user, sheet_id)
    return {**sheet_out(sheet, sheet.exam, detail=True), **sheet_caps(db, user, sheet), "exam": exam_view(db, user, sheet.exam, detail=False)}


@router.get("/sheets/{sheet_id}/pages/{n}")
def sheet_page(sheet_id: int, n: int, processed: bool = False, user: User = Depends(current_user), db: Session = Depends(get_db)):
    sheet = _sheet(db, user, sheet_id)
    if not 1 <= n <= len(sheet.pages):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such page")
    d = sheet_dir(sheet.exam_id, sheet.id)
    path = d / (f"proc_{sheet.pages[n-1]}" if processed else sheet.pages[n - 1])
    if not path.exists():
        path = d / sheet.pages[n - 1]
    return Response(read_file(path), media_type="image/png")


@router.post("/sheets/{sheet_id}/evaluate")
def re_evaluate(sheet_id: int, background: BackgroundTasks, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Run the AI again. Questions a teacher has already verified are left alone."""
    sheet = _sheet(db, user, sheet_id, "valuer")
    _require_approved(sheet.exam)
    if sheet.status in ("queued", "evaluating"):
        raise HTTPException(status.HTTP_409_CONFLICT, "This sheet is already being evaluated.")
    sheet.status, sheet.error = "queued", ""
    audit(db, user, "sheet.evaluate", f"sheet:{sheet.id}")
    db.commit()
    background.add_task(evaluate_sheet, sheet.id)
    return sheet_out(sheet, sheet.exam)


class RecheckIn(BaseModel):
    marks: float
    note: str = Field(min_length=3, max_length=2000)


class SheetRecheckIn(BaseModel):
    note: str = Field(default="", max_length=2000)


class AnswerPatch(BaseModel):
    transcript: str | None = None
    final_marks: float | None = None
    teacher_note: str | None = None
    verify: bool | None = None
    regrade: bool = False


@router.patch("/answers/{answer_id}")
def patch_answer(answer_id: int, body: AnswerPatch, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Teacher actions on one question: correct the reading, re-grade, set marks, verify/unverify."""
    answer = _answer(db, user, answer_id, "editor")
    exam, question = answer.sheet.exam, answer.question
    if answer.status == "verified" and exam_role(user, exam) == CAMP_CHIEF:
        raise HTTPException(status.HTTP_409_CONFLICT, "The examiner has verified this question. Use 'Change marks' to recheck it (a reason is required).")
    if answer.original_marks is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "The chief has already rechecked this question. Ask the chief to reopen the sheet.")
    if body.transcript is not None and body.transcript != answer.transcript:
        if answer.status == "verified":
            raise HTTPException(status.HTTP_409_CONFLICT, "Un-verify this question before changing its text.")
        answer.transcript, answer.source, answer.ocr_confidence = body.transcript, "teacher", 1.0
        answer.attempted = bool(body.transcript.strip())
        answer.ai_marks, answer.ai_breakdown, answer.ai_confidence, answer.ai_comment = None, [], None, ""
        answer.status, answer.flag_reasons = "flagged", ["Text was edited by a teacher; run the AI marking again or enter marks."]
    if body.regrade:
        _regrade(db, user, exam, answer, question)
    if body.teacher_note is not None:
        answer.teacher_note = body.teacher_note
    if body.final_marks is not None:
        if not 0 <= body.final_marks <= question.max_marks:
            raise HTTPException(422, f"Marks must be between 0 and {question.max_marks:g}")
        answer.final_marks = round_half(body.final_marks)
    if body.verify is True:
        marks = answer.final_marks if answer.final_marks is not None else answer.ai_marks
        if marks is None:
            raise HTTPException(422, "Enter marks for this question before verifying it.")
        answer.final_marks, answer.status = marks, "verified"
        answer.reviewed_by, answer.reviewed_at = user.id, datetime.now(timezone.utc)
        audit(db, user, "answer.verify", f"answer:{answer.id}", ai=answer.ai_marks, final=marks)
    elif body.verify is False and answer.status == "verified":
        answer.status = "ai_scored" if answer.ai_marks is not None else "flagged"
        answer.reviewed_by = answer.reviewed_at = None
        if answer.status == "flagged" and not answer.flag_reasons:
            answer.flag_reasons = ["Re-opened by a teacher."]
        audit(db, user, "answer.unverify", f"answer:{answer.id}")
    db.commit()
    return answer_out(answer)


def _regrade(db: Session, user: User, exam: Exam, answer: Answer, question) -> None:
    if exam.status != "rubric_approved":
        raise HTTPException(status.HTTP_409_CONFLICT, "The rubric must be approved before marking.")
    if answer.status == "verified":
        raise HTTPException(status.HTTP_409_CONFLICT, "Un-verify this question first.")
    from ..ai.grading import decide_flags

    flags = decide_flags(answer.transcript, answer.ocr_confidence, answer.attempted and bool(answer.transcript.strip()))
    try:
        provider = resolve_provider(db, user)
    except ProviderError as exc:
        raise HTTPException(422, str(exc))
    with usage.track() as used:
        grade_answer(db, provider, exam, answer, question, flags)
    answer.sheet.usage = usage.merge(answer.sheet.usage, used, getattr(provider, "model", "") or "", getattr(provider, "price", None))


@router.post("/answers/{answer_id}/regrade")
def regrade(answer_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    answer = _answer(db, user, answer_id, "editor")
    _regrade(db, user, answer.sheet.exam, answer, answer.question)
    audit(db, user, "answer.regrade", f"answer:{answer.id}")
    db.commit()
    return answer_out(answer)


@router.post("/sheets/{sheet_id}/accept-ai")
def accept_ai(sheet_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Verify every question the AI scored with no warnings. Flagged or review-recommended ones are never auto-accepted."""
    sheet = _sheet(db, user, sheet_id, "valuer")
    n = 0
    for a in sheet.answers:
        if a.status == "ai_scored" and not a.flag_reasons and a.ai_marks is not None:
            a.final_marks, a.status = a.ai_marks, "verified"
            a.reviewed_by, a.reviewed_at = user.id, datetime.now(timezone.utc)
            n += 1
    audit(db, user, "sheet.accept_ai", f"sheet:{sheet.id}", accepted=n)
    db.commit()
    return {"accepted": n, **sheet_out(sheet, sheet.exam, detail=True)}


# ---- results ---------------------------------------------------------------------------------

def _ai_total(usages: list[dict | None]) -> dict:
    """Tokens and cost across several usage records. Cost is None if any record has no price to count with."""
    used = [u for u in usages if u]
    costs = [u.get("cost_usd") for u in used]
    return {"tokens": sum(u.get("input_tokens", 0) + u.get("output_tokens", 0) for u in used),
            "cost_usd": None if any(c is None for c in costs) else round(sum(costs), 6)}


def _results(exam: Exam, sheets: list[AnswerSheet], caps: dict | None = None, include_prep: bool = False) -> dict:
    qs = exam.questions
    rows = []
    for s in sorted(sheets, key=lambda s: s.roll_no):
        by_q = {a.question_id: a for a in s.answers}
        marks = []
        for q in qs:
            a = by_q.get(q.id)
            marks.append({"question_id": q.id, "final": a.final_marks if a and a.status == "verified" else None,
                          "suggested": a.ai_marks if a and a.status == "ai_scored" else None,
                          "status": a.status if a else "pending"})
        rows.append({"sheet_id": s.id, "roll_no": s.roll_no, "student_name": s.student_name, **sheet_totals(s, exam), "marks": marks})
    finals = [r["final_total"] for r in rows if r["state"] == "finalized"]
    valuation = _ai_total([s.usage for s in sheets])
    prep = _ai_total([exam.usage]) if include_prep else {"tokens": 0, "cost_usd": 0.0}   # the chief's paper + rubric work
    both = _ai_total([*[s.usage for s in sheets], *([exam.usage] if include_prep else [])])
    stats = {"finalized": len(finals), "sheets": len(rows),
             "tokens": both["tokens"], "cost_usd": both["cost_usd"],
             "valuation_tokens": valuation["tokens"], "valuation_cost_usd": valuation["cost_usd"],
             "prep_tokens": prep["tokens"], "prep_cost_usd": prep["cost_usd"],
             "average": round(sum(finals) / len(finals), 2) if finals else None,
             "highest": max(finals) if finals else None, "lowest": min(finals) if finals else None}
    return {"exam": exam_out(exam, caps=caps), "questions": [{"id": q.id, "number": q.number, "max_marks": q.max_marks} for q in qs],
            "rows": rows, "stats": stats}


@router.get("/exams/{exam_id}/results")
def results(exam_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    exam = get_exam_for(db, user, exam_id)
    scope = valuer_scope(db, user, exam)
    caps = exam_caps(user, exam)
    include_prep = user.role == ROLE_CHAIRMAN or caps["can_prepare"]   # only those who see the whole exam see its prep cost
    return _results(exam, [s for s in exam.sheets if scope is None or s.uploaded_by in scope], caps, include_prep)


def _csv_cell(v) -> str:
    s = "" if v is None else str(v)
    return "'" + s if s[:1] in ("=", "+", "-", "@") else s  # neutralise spreadsheet formula injection


@router.get("/exams/{exam_id}/results.csv")
def results_csv(exam_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    exam = get_exam_for(db, user, exam_id)
    scope = valuer_scope(db, user, exam)
    data = _results(exam, [s for s in exam.sheets if scope is None or s.uploaded_by in scope])
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["Roll no", "Name", "State", *[f"Q{q['number']} (/{q['max_marks']:g})" for q in data["questions"]], f"Total (/{exam_out(exam)['total_marks']:g})"])
    for r in data["rows"]:
        w.writerow([_csv_cell(r["roll_no"]), _csv_cell(r["student_name"]), r["state"],
                    *[("" if m["final"] is None else f"{m['final']:g}") for m in r["marks"]],
                    f"{r['final_total']:g}" if r["state"] == "finalized" else ""])
    fname = re.sub(r"[^A-Za-z0-9_-]+", "_", exam.title) or "results"
    return Response(buf.getvalue(), media_type="text/csv", headers={"Content-Disposition": f'attachment; filename="{fname}.csv"'})


@router.post("/answers/{answer_id}/recheck")
def recheck_answer(answer_id: int, body: "RecheckIn", user: User = Depends(current_user), db: Session = Depends(get_db)):
    """A chief changes marks an additional has verified. The original marks are kept and a note is required."""
    answer = _answer(db, user, answer_id, "chief")
    sheet, question = answer.sheet, answer.question
    if sheet.rechecked_at is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "This sheet is already confirmed. Reopen it to change marks.")
    if answer.status != "verified":
        raise HTTPException(status.HTTP_409_CONFLICT, "The examiner has not verified this question yet.")
    if not 0 <= body.marks <= question.max_marks:
        raise HTTPException(422, f"Marks must be between 0 and {question.max_marks:g}")
    marks = round_half(body.marks)
    if marks == answer.final_marks:
        raise HTTPException(422, "These are the same marks the examiner gave. If they are correct, confirm the whole sheet instead.")
    if answer.original_marks is None:
        answer.original_marks = answer.final_marks
    audit(db, user, "answer.recheck", f"answer:{answer.id}", before=answer.final_marks, after=marks, note=body.note)
    answer.final_marks, answer.recheck_note = marks, body.note.strip()
    answer.rechecked_by, answer.rechecked_at = user.id, datetime.now(timezone.utc)
    db.commit()
    return answer_out(answer)


@router.post("/sheets/{sheet_id}/recheck")
def confirm_recheck(sheet_id: int, body: "SheetRecheckIn", user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The chief confirms the sheet after checking it. The additional can no longer change it."""
    sheet = _sheet(db, user, sheet_id, "chief")
    t = sheet_totals(sheet, sheet.exam)
    if t["state"] != "finalized":
        raise HTTPException(status.HTTP_409_CONFLICT, "The examiner has not finished this sheet yet (every question must be verified).")
    sheet.rechecked_by, sheet.rechecked_at, sheet.recheck_note = user.id, datetime.now(timezone.utc), body.note.strip()
    audit(db, user, "sheet.recheck", f"sheet:{sheet.id}", changes=sum(1 for a in sheet.answers if a.original_marks is not None))
    db.commit()
    return {**sheet_out(sheet, sheet.exam, detail=True), **sheet_caps(db, user, sheet)}


@router.delete("/sheets/{sheet_id}/recheck")
def reopen_recheck(sheet_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The chief reopens a confirmed sheet, for example to correct a mistake or let the examiner fix something."""
    sheet = _sheet(db, user, sheet_id, "chief")
    sheet.rechecked_by = sheet.rechecked_at = None
    audit(db, user, "sheet.recheck_reopen", f"sheet:{sheet.id}")
    db.commit()
    return {**sheet_out(sheet, sheet.exam, detail=True), **sheet_caps(db, user, sheet)}


@router.get("/dashboard")
def dashboard(user: User = Depends(current_user), db: Session = Depends(get_db)):
    if user.role == ROLE_ADMIN:
        return {"admin": admin_summary(user, db), "totals": None, "exams": []}
    q = select(Exam)
    cond = visible_exam_filter(user)
    if cond is not None:
        q = q.where(cond)
    totals = {"exams": 0, "awaiting_rubric": 0, "sheets": 0, "finalized": 0, "needs_attention": 0, "ready_to_verify": 0,
              "processing": 0, "flagged_questions": 0, "awaiting_recheck": 0, "rechecked": 0}
    rows = []
    for e in db.scalars(q.order_by(Exam.created_at.desc())).all():
        scope = valuer_scope(db, user, e)
        row = {"id": e.id, "title": e.title, "subject": e.subject.name, "program": e.subject.program.name, "status": e.status,
               "my_role": exam_caps(user, e)["my_role"], "sheets": 0, "finalized": 0, "rechecked": 0, "needs_attention": 0}
        totals["exams"] += 1
        if e.status != "rubric_approved":
            totals["awaiting_rubric"] += 1
        for s in e.sheets:
            if scope is not None and s.uploaded_by not in scope:
                continue
            t = sheet_totals(s, e)
            totals["sheets"] += 1
            row["sheets"] += 1
            totals["flagged_questions"] += t["flagged"]
            if t["state"] == "finalized":
                totals["finalized"] += 1
                row["finalized"] += 1
                if s.rechecked_at:
                    totals["rechecked"] += 1
                    row["rechecked"] += 1
                else:
                    totals["awaiting_recheck"] += 1
            elif t["state"] == "needs_attention":
                totals["needs_attention"] += 1
                row["needs_attention"] += 1
            elif t["state"] == "ready_to_verify":
                totals["ready_to_verify"] += 1
            elif t["state"] in ("queued", "evaluating"):
                totals["processing"] += 1
        rows.append(row)
    return {"admin": None, "totals": totals, "exams": rows}


@router.get("/overview/results")
def results_overview(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Chairperson: every student's result, sectioned by department, then class, then exam. Read-only."""
    require_role(user, ROLE_CHAIRMAN)
    out = []
    for d in db.scalars(select(Department).order_by(Department.name)).all():
        classes = []
        for p in sorted(d.programs, key=lambda p: p.name):
            exams = []
            for sub in p.subjects:
                for e in sub.exams:
                    rows = []
                    for sh in sorted(e.sheets, key=lambda x: x.roll_no):
                        t = sheet_totals(sh, e)
                        rows.append({"sheet_id": sh.id, "roll_no": sh.roll_no, "student_name": sh.student_name, "state": t["state"],
                                     "total": t["final_total"] if t["state"] == "finalized" else t["suggested_total"],
                                     "is_final": t["state"] == "finalized", "max_total": t["max_total"],
                                     "examiner": {"name": sh.uploader.name, "staff_id": sh.uploader.staff_id},
                                     "approved_by": sh.rechecker.name if sh.rechecker else None})
                    exams.append({**exam_out(e), "sheets": rows, "ai": _ai_total([e.usage, *[sh.usage for sh in e.sheets]])})
            classes.append({"id": p.id, "name": p.name, "exams": exams})
        out.append({"id": d.id, "name": d.name, "classes": classes})
    return out
