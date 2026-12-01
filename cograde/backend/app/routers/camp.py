"""The chairperson builds the camp team from the pool of teachers.

Order matters: chiefs are allocated first (each gets a unique code, CHIEF-001, CHIEF-002 ...). Then the remaining
teachers are allocated as additionals, each placed under one chief. A chief, their additionals and the chief's
exams form a bubble.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..access import require_role
from ..db import get_db
from ..ids import next_chief_code
from ..models import CAMP_ADDITIONAL, CAMP_CHIEF, ROLE_CHAIRMAN, ROLE_TEACHER, AnswerSheet, Exam, User
from ..routers.exams import audit
from ..security import current_user

router = APIRouter(prefix="/api/camp", tags=["camp"])


def _sheet_counts(db: Session) -> dict[int, int]:
    return dict(db.execute(select(AnswerSheet.uploaded_by, func.count()).group_by(AnswerSheet.uploaded_by)).all())


def _person(u: User, sheets: dict[int, int]) -> dict:
    return {"user_id": u.id, "name": u.name, "email": u.email, "staff_id": u.staff_id,
            "department": u.department.name if u.department else None, "sheets": sheets.get(u.id, 0)}


def overview_data(db: Session) -> dict:
    sheets = _sheet_counts(db)
    teachers = db.scalars(select(User).where(User.role == ROLE_TEACHER, User.active.is_(True)).order_by(User.name)).all()
    chiefs = sorted((u for u in teachers if u.camp_role == CAMP_CHIEF), key=lambda u: u.chief_code or "")
    exams_by_chief: dict[int, list] = {}
    for e in db.scalars(select(Exam).where(Exam.chief_id.is_not(None)).order_by(Exam.created_at)).all():
        exams_by_chief.setdefault(e.chief_id, []).append({"id": e.id, "title": e.title, "paper_number": e.paper_number})
    chair = db.scalar(select(User).where(User.role == ROLE_CHAIRMAN))
    return {
        "chairman": {"id": chair.id, "name": chair.name, "staff_id": chair.staff_id} if chair else None,
        "chiefs": [{**_person(c, sheets), "chief_code": c.chief_code, "exams": exams_by_chief.get(c.id, []),
                    "additionals": [_person(a, sheets) for a in teachers if a.camp_role == CAMP_ADDITIONAL and a.chief_id == c.id]}
                   for c in chiefs],
        "unallocated": [_person(u, sheets) for u in teachers if u.camp_role is None],
    }


@router.get("/overview")
def overview(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Chiefs with their additionals and exams, plus the teachers not allocated yet."""
    require_role(user, ROLE_CHAIRMAN)
    return overview_data(db)


def _free_teacher(db: Session, user_id: int) -> User:
    t = db.get(User, user_id)
    if t is None or t.role != ROLE_TEACHER or not t.active:
        raise HTTPException(422, "Choose an active teacher from the pool")
    if t.camp_role is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, f"{t.name} is already allocated as {t.camp_role}. Remove them first to change their role.")
    return t


class ChiefIn(BaseModel):
    user_id: int


@router.post("/chiefs", status_code=201)
def make_chief(body: ChiefIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    require_role(user, ROLE_CHAIRMAN)
    t = _free_teacher(db, body.user_id)
    t.camp_role, t.chief_code, t.chief_id = CAMP_CHIEF, next_chief_code(db), None
    audit(db, user, "camp.chief", f"user:{t.id}", chief_code=t.chief_code)
    db.commit()
    return overview_data(db)


class AdditionalIn(BaseModel):
    user_id: int
    chief_id: int


def _chief(db: Session, chief_id: int) -> User:
    c = db.get(User, chief_id)
    if c is None or c.camp_role != CAMP_CHIEF or not c.active:
        raise HTTPException(422, "Choose one of the allocated chiefs")
    return c


@router.post("/additionals", status_code=201)
def make_additional(body: AdditionalIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Allocate a teacher as an additional under a chief. A chief is always required."""
    require_role(user, ROLE_CHAIRMAN)
    chief = _chief(db, body.chief_id)
    t = _free_teacher(db, body.user_id)
    t.camp_role, t.chief_id, t.chief_code = CAMP_ADDITIONAL, chief.id, None
    audit(db, user, "camp.additional", f"user:{t.id}", chief=chief.id)
    db.commit()
    return overview_data(db)


class MoveIn(BaseModel):
    chief_id: int


@router.patch("/additionals/{user_id}")
def move_additional(user_id: int, body: MoveIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Put an additional under a different chief. Not once they have valuated sheets: those belong to the old chief's exams."""
    require_role(user, ROLE_CHAIRMAN)
    t = db.get(User, user_id)
    if t is None or t.camp_role != CAMP_ADDITIONAL:
        raise HTTPException(404, "Additional not found")
    chief = _chief(db, body.chief_id)
    if db.scalar(select(AnswerSheet.id).where(AnswerSheet.uploaded_by == t.id).limit(1)):
        raise HTTPException(status.HTTP_409_CONFLICT, f"{t.name} has already valuated sheets, so they cannot move to another chief.")
    t.chief_id = chief.id
    audit(db, user, "camp.move", f"user:{t.id}", chief=chief.id)
    db.commit()
    return overview_data(db)


@router.delete("/members/{user_id}")
def deallocate(user_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Return a chief or additional to the pool. Refused while it would strand work or people."""
    require_role(user, ROLE_CHAIRMAN)
    t = db.get(User, user_id)
    if t is None or t.camp_role is None:
        raise HTTPException(404, "That teacher is not allocated")
    if t.camp_role == CAMP_CHIEF:
        if db.scalar(select(User.id).where(User.chief_id == t.id).limit(1)):
            raise HTTPException(status.HTTP_409_CONFLICT, f"{t.name} still has additionals. Move or remove them first.")
        if db.scalar(select(Exam.id).where(Exam.chief_id == t.id).limit(1)):
            raise HTTPException(status.HTTP_409_CONFLICT, f"{t.name} is the chief of an exam. Give the exam to another chief first.")
    elif db.scalar(select(AnswerSheet.id).where(AnswerSheet.uploaded_by == t.id).limit(1)):
        raise HTTPException(status.HTTP_409_CONFLICT, f"{t.name} has already valuated sheets, so they cannot be removed.")
    audit(db, user, "camp.remove", f"user:{t.id}", was=t.camp_role)
    t.camp_role = t.chief_id = t.chief_code = None
    db.commit()
    return overview_data(db)
