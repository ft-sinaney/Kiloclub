"""Turn ORM objects into JSON-ready dicts."""
from __future__ import annotations

from .ai.textutil import analyse_markers
from .models import Answer, AnswerSheet, Exam, Question, User
from .rubric import rubric_problems


def user_out(u: User) -> dict:
    return {"id": u.id, "name": u.name, "email": u.email, "staff_id": u.staff_id, "role": u.role,
            "camp_role": u.camp_role, "chief_code": u.chief_code, "chief_id": u.chief_id,
            "department_id": u.department_id, "department": u.department.name if u.department else None}


def question_out(q: Question) -> dict:
    return {"id": q.id, "number": q.number, "text": q.text, "max_marks": q.max_marks, "rubric": q.rubric,
            "rubric_total": round(sum(float(c["marks"]) for c in q.rubric), 6)}


def answer_out(a: Answer, include_markers: bool = True) -> dict:
    q = a.question
    d = {
        "id": a.id, "sheet_id": a.sheet_id, "question_id": a.question_id, "question_number": q.number,
        "question_text": q.text, "max_marks": q.max_marks, "rubric": q.rubric,
        "transcript": a.transcript, "source": a.source, "ocr_confidence": a.ocr_confidence,
        "attempted": a.attempted, "status": a.status, "flag_reasons": a.flag_reasons or [],
        "ai_marks": a.ai_marks, "ai_breakdown": a.ai_breakdown or [], "ai_confidence": a.ai_confidence,
        "ai_comment": a.ai_comment, "graded_rubric_version": a.graded_rubric_version,
        "final_marks": a.final_marks, "teacher_note": a.teacher_note,
        "reviewed_by": a.reviewed_by, "reviewed_at": a.reviewed_at,
        "original_marks": a.original_marks, "recheck_note": a.recheck_note,
        "rechecked_by": a.rechecker.name if a.rechecker else None, "rechecked_at": a.rechecked_at,
    }
    if include_markers:
        m = analyse_markers(a.transcript or "")
        d["uncertain_words"] = m["uncertain_words"]
        d["illegible_count"] = m["illegible_count"]
    return d


def sheet_totals(sheet: AnswerSheet, exam: Exam) -> dict:
    answers = {a.question_id: a for a in sheet.answers}
    max_total = sum(q.max_marks for q in exam.questions)
    final = suggested = 0.0
    verified = flagged = review = ai_scored = 0
    for q in exam.questions:
        a = answers.get(q.id)
        if a is None:
            continue
        if a.status == "verified":
            verified += 1
            final += a.final_marks or 0
            suggested += a.final_marks or 0
        else:
            if a.status == "flagged":
                flagged += 1
            elif a.status == "ai_scored":
                ai_scored += 1
                if a.flag_reasons:
                    review += 1
                suggested += a.ai_marks or 0
    n = len(exam.questions)
    if sheet.status != "evaluated":
        state = sheet.status
    elif n and verified == n:
        state = "finalized"
    elif flagged:
        state = "needs_attention"
    else:
        state = "ready_to_verify"
    return {"max_total": max_total, "final_total": final, "suggested_total": suggested, "questions": n,
            "verified": verified, "flagged": flagged, "review_recommended": review, "ai_scored": ai_scored, "state": state}


def sheet_out(sheet: AnswerSheet, exam: Exam, detail: bool = False) -> dict:
    d = {
        "id": sheet.id, "exam_id": sheet.exam_id, "roll_no": sheet.roll_no, "student_name": sheet.student_name,
        "status": sheet.status, "error": sheet.error, "engine": sheet.engine, "created_at": sheet.created_at,
        "evaluated_at": sheet.evaluated_at, "page_count": len(sheet.pages), "uploaded_by": sheet.uploaded_by,
        "has_typed_text": bool(sheet.typed_text), "usage": sheet.usage, **sheet_totals(sheet, exam),
        "valuer": {"id": sheet.uploaded_by, "name": sheet.uploader.name, "staff_id": sheet.uploader.staff_id},
        "rechecked_by": sheet.rechecker.name if sheet.rechecker else None, "rechecked_at": sheet.rechecked_at,
        "recheck_note": sheet.recheck_note, "recheck_changes": sum(1 for a in sheet.answers if a.original_marks is not None),
    }
    if detail:
        by_q = {a.question_id: a for a in sheet.answers}
        d["page_quality"] = sheet.page_quality
        d["ocr_text"] = sheet.ocr_text
        d["answers"] = [answer_out(by_q[q.id]) for q in exam.questions if q.id in by_q]
    return d


def exam_out(exam: Exam, detail: bool = False, caps: dict | None = None) -> dict:
    sheets = exam.sheets
    d = {
        "id": exam.id, "title": exam.title, "paper_number": exam.paper_number, "subject_id": exam.subject_id, "subject": exam.subject.name,
        "subject_code": exam.subject.code, "program": exam.subject.program.name,
        "department": exam.subject.program.department.name,
        "semester": exam.semester or exam.subject.semester,
        "start_date": exam.start_date, "end_date": exam.end_date,
        "chief": ({"id": exam.chief.id, "name": exam.chief.name, "staff_id": exam.chief.staff_id, "chief_code": exam.chief.chief_code}
                  if exam.chief else None),
        "status": exam.status, "rubric_source": exam.rubric_source, "rubric_version": exam.rubric_version,
        "rubric_approved_at": exam.rubric_approved_at, "rubric_approved_by": exam.rubric_approved_by,
        "created_at": exam.created_at, "created_by": exam.created_by,
        "question_count": len(exam.questions), "total_marks": sum(q.max_marks for q in exam.questions),
        "sheet_count": len(sheets), "has_syllabus": bool(exam.syllabus_text.strip() or exam.syllabus_pages),
        "has_question_paper": bool(exam.qp_text.strip() or exam.qp_pages),
        "qp_page_count": len(exam.qp_pages), "syllabus_page_count": len(exam.syllabus_pages),
    }
    if caps:
        d.update(caps)
    if detail:
        d["questions"] = [question_out(q) for q in exam.questions]
        d["rubric_problems"] = rubric_problems(exam.questions) if exam.questions and any(q.rubric for q in exam.questions) else []
        d["qp_text"] = exam.qp_text
        d["syllabus_excerpt"] = exam.syllabus_text[:1500]
    return d
