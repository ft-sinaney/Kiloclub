"""Answer sheets: upload, evaluate, teacher review, results."""
from __future__ import annotations

import csv
import io
import re
from datetime import datetime, timezone
from pathlib import PurePath

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Response, UploadFile, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .. import config
from ..access import get_exam_for, require_read, require_write, visible_subject_ids
from ..ai import get_provider, usage
from ..ai.documents import load_upload
from ..ai.textutil import round_half
from ..ai.types import ProviderError
from ..db import get_db
from ..evaluator import evaluate_sheet, grade_answer
from ..files import read_file, sheet_dir, write_file
from ..models import Answer, AnswerSheet, Exam, User
from ..security import current_user
from ..serializers import answer_out, exam_out, sheet_out, sheet_totals
from .exams import _read_uploads, audit

router = APIRouter(prefix="/api", tags=["sheets"])


def _require_approved(exam: Exam) -> None:
    if exam.status != "rubric_approved":
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "The rubric must be approved before answer sheets can be uploaded or marked.",
        )


def _get_sheet(db: Session, user: User, sheet_id: int, write: bool = False) -> AnswerSheet:
    sheet = db.get(AnswerSheet, sheet_id)
    if sheet is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Answer sheet not found")
    (require_write if write else require_read)(db, user, sheet.exam.subject)
    return sheet


def _get_answer(db: Session, user: User, answer_id: int, write: bool = False) -> Answer:
    answer = db.get(Answer, answer_id)
    if answer is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Answer not found")
    (require_write if write else require_read)(db, user, answer.sheet.exam.subject)
    return answer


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
    sheets = sorted(exam.sheets, key=lambda s: s.roll_no)
    return [sheet_out(s, exam) for s in sheets]


@router.post("/exams/{exam_id}/sheets", status_code=201)
async def upload_sheet(
    exam_id: int, background: BackgroundTasks, roll_no: str = Form(...), student_name: str = Form(""), typed_text: str = Form(""),
    files: list[UploadFile] | None = File(None), user: User = Depends(current_user), db: Session = Depends(get_db),
):
    exam = get_exam_for(db, user, exam_id, write=True)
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
    exam = get_exam_for(db, user, exam_id, write=True)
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
    sheet = _get_sheet(db, user, sheet_id)
    return {**sheet_out(sheet, sheet.exam, detail=True), "exam": exam_out(sheet.exam)}


@router.get("/sheets/{sheet_id}/pages/{n}")
def sheet_page(sheet_id: int, n: int, processed: bool = False, user: User = Depends(current_user), db: Session = Depends(get_db)):
    sheet = _get_sheet(db, user, sheet_id)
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
    sheet = _get_sheet(db, user, sheet_id, write=True)
    _require_approved(sheet.exam)
    if sheet.status in ("queued", "evaluating"):
        raise HTTPException(status.HTTP_409_CONFLICT, "This sheet is already being evaluated.")
    sheet.status, sheet.error = "queued", ""
    audit(db, user, "sheet.evaluate", f"sheet:{sheet.id}")
    db.commit()
    background.add_task(evaluate_sheet, sheet.id)
    return sheet_out(sheet, sheet.exam)


class AnswerPatch(BaseModel):
    transcript: str | None = None
    final_marks: float | None = None
    teacher_note: str | None = None
    verify: bool | None = None
    regrade: bool = False


@router.patch("/answers/{answer_id}")
def patch_answer(answer_id: int, body: AnswerPatch, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Teacher actions on one question: correct the reading, re-grade, set marks, verify/unverify."""
    answer = _get_answer(db, user, answer_id, write=True)
    exam, question = answer.sheet.exam, answer.question
    if body.transcript is not None and body.transcript != answer.transcript:
        if answer.status == "verified":
            raise HTTPException(status.HTTP_409_CONFLICT, "Un-verify this question before changing its text.")
        answer.transcript, answer.source, answer.ocr_confidence = body.transcript, "teacher", 1.0
        answer.attempted = bool(body.transcript.strip())
        answer.ai_marks, answer.ai_breakdown, answer.ai_confidence, answer.ai_comment = None, [], None, ""
        answer.status, answer.flag_reasons = "flagged", ["Text was edited by a teacher; run the AI marking again or enter marks."]
    if body.regrade:
        _regrade(db, exam, answer, question)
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


def _regrade(db: Session, exam: Exam, answer: Answer, question) -> None:
    if exam.status != "rubric_approved":
        raise HTTPException(status.HTTP_409_CONFLICT, "The rubric must be approved before marking.")
    if answer.status == "verified":
        raise HTTPException(status.HTTP_409_CONFLICT, "Un-verify this question first.")
    from ..ai.grading import decide_flags

    flags = decide_flags(answer.transcript, answer.ocr_confidence, answer.attempted and bool(answer.transcript.strip()))
    provider = get_provider()
    with usage.track() as used:
        grade_answer(db, provider, exam, answer, question, flags)
    answer.sheet.usage = usage.merge(answer.sheet.usage, used, getattr(provider, "model", "") or "")


@router.post("/answers/{answer_id}/regrade")
def regrade(answer_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    answer = _get_answer(db, user, answer_id, write=True)
    _regrade(db, answer.sheet.exam, answer, answer.question)
    audit(db, user, "answer.regrade", f"answer:{answer.id}")
    db.commit()
    return answer_out(answer)


@router.post("/sheets/{sheet_id}/accept-ai")
def accept_ai(sheet_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Verify every question the AI scored with no warnings. Flagged or review-recommended ones are never auto-accepted."""
    sheet = _get_sheet(db, user, sheet_id, write=True)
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

def _results(exam: Exam) -> dict:
    qs = exam.questions
    rows = []
    for s in sorted(exam.sheets, key=lambda s: s.roll_no):
        by_q = {a.question_id: a for a in s.answers}
        marks = []
        for q in qs:
            a = by_q.get(q.id)
            marks.append({"question_id": q.id, "final": a.final_marks if a and a.status == "verified" else None,
                          "suggested": a.ai_marks if a and a.status == "ai_scored" else None,
                          "status": a.status if a else "pending"})
        rows.append({"sheet_id": s.id, "roll_no": s.roll_no, "student_name": s.student_name, **sheet_totals(s, exam), "marks": marks})
    finals = [r["final_total"] for r in rows if r["state"] == "finalized"]
    used = [s.usage for s in exam.sheets if s.usage]
    costs = [u["cost_usd"] for u in used if u.get("cost_usd") is not None]
    stats = {"finalized": len(finals), "sheets": len(rows),
             "tokens": sum(u.get("input_tokens", 0) + u.get("output_tokens", 0) for u in used),
             "cost_usd": round(sum(costs), 6) if costs and len(costs) == len(used) else None,
             "average": round(sum(finals) / len(finals), 2) if finals else None,
             "highest": max(finals) if finals else None, "lowest": min(finals) if finals else None}
    return {"exam": exam_out(exam), "questions": [{"id": q.id, "number": q.number, "max_marks": q.max_marks} for q in qs],
            "rows": rows, "stats": stats}


@router.get("/exams/{exam_id}/results")
def results(exam_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return _results(get_exam_for(db, user, exam_id))


def _csv_cell(v) -> str:
    s = "" if v is None else str(v)
    return "'" + s if s[:1] in ("=", "+", "-", "@") else s  # neutralise spreadsheet formula injection


@router.get("/exams/{exam_id}/results.csv")
def results_csv(exam_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    exam = get_exam_for(db, user, exam_id)
    data = _results(exam)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["Roll no", "Name", "State", *[f"Q{q['number']} (/{q['max_marks']:g})" for q in data["questions"]], f"Total (/{exam_out(exam)['total_marks']:g})"])
    for r in data["rows"]:
        w.writerow([_csv_cell(r["roll_no"]), _csv_cell(r["student_name"]), r["state"],
                    *[("" if m["final"] is None else f"{m['final']:g}") for m in r["marks"]],
                    f"{r['final_total']:g}" if r["state"] == "finalized" else ""])
    fname = re.sub(r"[^A-Za-z0-9_-]+", "_", exam.title) or "results"
    return Response(buf.getvalue(), media_type="text/csv", headers={"Content-Disposition": f'attachment; filename="{fname}.csv"'})


@router.get("/dashboard")
def dashboard(user: User = Depends(current_user), db: Session = Depends(get_db)):
    ids = visible_subject_ids(db, user)
    q = select(Exam)
    if ids is not None:
        q = q.where(Exam.subject_id.in_(ids or {-1}))
    exams = db.scalars(q.order_by(Exam.created_at.desc())).all()
    per_dept: dict[str, dict] = {}
    totals = {"exams": 0, "awaiting_rubric": 0, "sheets": 0, "finalized": 0, "needs_attention": 0, "ready_to_verify": 0, "processing": 0, "flagged_questions": 0}
    for e in exams:
        dept = e.subject.program.department.name
        d = per_dept.setdefault(dept, {"department": dept, "exams": 0, "sheets": 0, "finalized": 0, "needs_attention": 0})
        d["exams"] += 1
        totals["exams"] += 1
        if e.status != "rubric_approved":
            totals["awaiting_rubric"] += 1
        for s in e.sheets:
            t = sheet_totals(s, e)
            totals["sheets"] += 1
            d["sheets"] += 1
            totals["flagged_questions"] += t["flagged"]
            if t["state"] == "finalized":
                totals["finalized"] += 1
                d["finalized"] += 1
            elif t["state"] == "needs_attention":
                totals["needs_attention"] += 1
                d["needs_attention"] += 1
            elif t["state"] == "ready_to_verify":
                totals["ready_to_verify"] += 1
            elif t["state"] in ("queued", "evaluating"):
                totals["processing"] += 1
    return {"totals": totals, "departments": sorted(per_dept.values(), key=lambda d: d["department"]),
            "recent_exams": [exam_out(e) for e in exams[:6]]}
