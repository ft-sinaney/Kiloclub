"""Role-based access. Every authorization decision in the API goes through here.

chief   - read-only on everything. May create departments and HOD accounts (org setup, not exam data).
hod     - read + write on every subject in their own department.
teacher - read + write only on subjects they are assigned to. Teachers assigned to the
          same subject share its exams, rubrics, sheets and marks.
"""
from __future__ import annotations

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import ROLE_CHIEF, ROLE_HOD, ROLE_TEACHER, Exam, Program, Subject, TeacherSubject, User


def visible_subject_ids(db: Session, user: User) -> set[int] | None:
    """Subject ids the user can read. None means 'all' (chief)."""
    if user.role == ROLE_CHIEF:
        return None
    if user.role == ROLE_HOD:
        rows = db.execute(
            select(Subject.id).join(Program, Subject.program_id == Program.id).where(
                Program.department_id == user.department_id
            )
        ).all()
        return {r[0] for r in rows}
    rows = db.execute(select(TeacherSubject.subject_id).where(TeacherSubject.teacher_id == user.id)).all()
    return {r[0] for r in rows}


def can_read_subject(db: Session, user: User, subject: Subject) -> bool:
    ids = visible_subject_ids(db, user)
    return ids is None or subject.id in ids


def can_write_subject(db: Session, user: User, subject: Subject) -> bool:
    if user.role == ROLE_CHIEF:
        return False
    return can_read_subject(db, user, subject)


def require_read(db: Session, user: User, subject: Subject) -> None:
    if not can_read_subject(db, user, subject):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "You do not have access to this subject")


def require_write(db: Session, user: User, subject: Subject) -> None:
    if user.role == ROLE_CHIEF:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "The chief role is view-only")
    if not can_read_subject(db, user, subject):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "You do not have access to this subject")


def get_exam_for(db: Session, user: User, exam_id: int, write: bool = False) -> Exam:
    exam = db.get(Exam, exam_id)
    if exam is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Exam not found")
    (require_write if write else require_read)(db, user, exam.subject)
    return exam


def require_role(user: User, *roles: str) -> None:
    if user.role not in roles:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Your role cannot do this")


__all__ = [
    "visible_subject_ids", "can_read_subject", "can_write_subject", "require_read",
    "require_write", "get_exam_for", "require_role", "ROLE_CHIEF", "ROLE_HOD", "ROLE_TEACHER",
]
