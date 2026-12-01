"""The chairman builds the valuation team for each paper from the pool of all teachers."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..access import require_role
from ..db import get_db
from ..models import CAMP_ADDITIONAL, CAMP_CHIEF, ROLE_CHAIRMAN, ROLE_TEACHER, Assignment, AnswerSheet, Exam, Subject, User
from ..routers.exams import audit
from ..security import current_user

router = APIRouter(prefix="/api/camp", tags=["camp"])


def _team(db: Session, subject: Subject) -> dict:
    rows = db.execute(select(Assignment, User).join(User, User.id == Assignment.user_id)
                      .where(Assignment.subject_id == subject.id).order_by(User.name)).all()
    sheets = {}
    for exam in db.scalars(select(Exam).where(Exam.subject_id == subject.id)).all():
        for s in exam.sheets:
            sheets[s.uploaded_by] = sheets.get(s.uploaded_by, 0) + 1

    def person(a: Assignment, u: User) -> dict:
        return {"assignment_id": a.id, "user_id": u.id, "name": u.name, "email": u.email, "staff_id": u.staff_id, "sheets": sheets.get(u.id, 0)}

    chiefs = [{**person(a, u), "additionals": [{**person(b, v), "chief_id": b.chief_id} for b, v in rows
                                                 if b.camp_role == CAMP_ADDITIONAL and b.chief_id == u.id]}
              for a, u in rows if a.camp_role == CAMP_CHIEF]
    loose = [{**person(a, u), "chief_id": None} for a, u in rows if a.camp_role == CAMP_ADDITIONAL and a.chief_id is None]
    return {"subject_id": subject.id, "name": subject.name, "code": subject.code, "semester": subject.semester,
            "program": subject.program.name, "department": subject.program.department.name,
            "exams": len(subject.exams), "chiefs": chiefs, "unplaced_additionals": loose}


@router.get("/overview")
def overview(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Every paper with its chiefs and the additionals under each."""
    require_role(user, ROLE_CHAIRMAN)
    return [_team(db, s) for s in db.scalars(select(Subject).order_by(Subject.name)).all()]


@router.get("/teachers")
def teacher_pool(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """All active teachers, whatever their department, with what they are already assigned to."""
    require_role(user, ROLE_CHAIRMAN)
    out = []
    for t in db.scalars(select(User).where(User.role == ROLE_TEACHER, User.active.is_(True)).order_by(User.name)).all():
        rows = db.execute(select(Assignment, Subject).join(Subject, Subject.id == Assignment.subject_id).where(Assignment.user_id == t.id)).all()
        out.append({"id": t.id, "name": t.name, "email": t.email, "staff_id": t.staff_id, "department": t.department.name if t.department else None,
                    "assignments": [{"assignment_id": a.id, "subject_id": s.id, "subject": s.name, "camp_role": a.camp_role} for a, s in rows]})
    return out


class AssignIn(BaseModel):
    subject_id: int
    user_id: int
    camp_role: str
    chief_id: int | None = None


def _chief_assignment(db: Session, subject_id: int, chief_user_id: int) -> Assignment | None:
    return db.scalar(select(Assignment).where(Assignment.subject_id == subject_id, Assignment.user_id == chief_user_id,
                                              Assignment.camp_role == CAMP_CHIEF))


@router.post("/assignments", status_code=201)
def assign(body: AssignIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    require_role(user, ROLE_CHAIRMAN)
    subject = db.get(Subject, body.subject_id)
    teacher = db.get(User, body.user_id)
    if subject is None:
        raise HTTPException(404, "Paper not found")
    if teacher is None or teacher.role != ROLE_TEACHER or not teacher.active:
        raise HTTPException(422, "Choose an active teacher from the pool")
    if body.camp_role not in (CAMP_CHIEF, CAMP_ADDITIONAL):
        raise HTTPException(422, "Role must be 'chief' or 'additional'")
    if body.camp_role == CAMP_CHIEF and body.chief_id is not None:
        raise HTTPException(422, "A chief does not report to another chief")
    if body.chief_id is not None and _chief_assignment(db, subject.id, body.chief_id) is None:
        raise HTTPException(422, "Choose a chief who is assigned to this paper")
    if db.scalar(select(Assignment.id).where(Assignment.subject_id == subject.id, Assignment.user_id == teacher.id)):
        raise HTTPException(status.HTTP_409_CONFLICT, f"{teacher.name} is already on this paper's team. Remove them first to change their role.")
    a = Assignment(subject_id=subject.id, user_id=teacher.id, camp_role=body.camp_role, chief_id=body.chief_id, assigned_by=user.id)
    db.add(a)
    audit(db, user, "camp.assign", f"subject:{subject.id}", target_user=teacher.id, role=body.camp_role, chief=body.chief_id)
    db.commit()
    return _team(db, subject)


class MoveIn(BaseModel):
    chief_id: int | None = None


@router.patch("/assignments/{assignment_id}")
def move_additional(assignment_id: int, body: MoveIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Put an additional under a different chief (or under none)."""
    require_role(user, ROLE_CHAIRMAN)
    a = db.get(Assignment, assignment_id)
    if a is None:
        raise HTTPException(404, "Assignment not found")
    if a.camp_role != CAMP_ADDITIONAL:
        raise HTTPException(422, "Only additionals report to a chief")
    if body.chief_id is not None and _chief_assignment(db, a.subject_id, body.chief_id) is None:
        raise HTTPException(422, "Choose a chief who is assigned to this paper")
    a.chief_id = body.chief_id
    audit(db, user, "camp.move", f"assignment:{a.id}", chief=body.chief_id)
    db.commit()
    return _team(db, a.subject)


@router.delete("/assignments/{assignment_id}")
def unassign(assignment_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    require_role(user, ROLE_CHAIRMAN)
    a = db.get(Assignment, assignment_id)
    if a is None:
        raise HTTPException(404, "Assignment not found")
    subject = a.subject
    if a.camp_role == CAMP_ADDITIONAL:
        has_sheets = db.scalar(select(AnswerSheet.id).join(Exam, Exam.id == AnswerSheet.exam_id)
                               .where(Exam.subject_id == subject.id, AnswerSheet.uploaded_by == a.user_id).limit(1))
        if has_sheets:
            raise HTTPException(status.HTTP_409_CONFLICT, "This examiner has already valuated sheets on this paper, so they cannot be removed. Move them to another chief instead.")
    else:  # removing a chief: their additionals stay on the paper, unplaced until the chairman moves them
        for b in db.scalars(select(Assignment).where(Assignment.subject_id == subject.id, Assignment.chief_id == a.user_id)).all():
            b.chief_id = None
    audit(db, user, "camp.unassign", f"subject:{subject.id}", target_user=a.user_id, role=a.camp_role)
    db.delete(a)
    db.commit()
    return _team(db, subject)
