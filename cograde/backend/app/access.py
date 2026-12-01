"""Role-based access. Every authorization decision in the API goes through here.

Account roles:  admin | chairman | teacher.   Camp roles (per paper, set by the chairman): chief | additional.

                         paper & rubric      valuate sheets        see sheets                    change marks
  admin                  -                   -                     none (accounts/catalog only)  -
  chairman               read all            -                     all                           - (view-only)
  chief (of a paper)     prepare + approve   -                     their additionals' sheets     recheck (needs a note)
  additional (of a paper) read               upload, AI, verify    their own sheets              own sheets, until rechecked

To change who may do what, change this file. Nothing else decides access.
"""
from __future__ import annotations

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import (
    CAMP_ADDITIONAL, CAMP_CHIEF, ROLE_ADMIN, ROLE_CHAIRMAN, ROLE_TEACHER, Assignment, AnswerSheet, Exam, Subject, User,
)


def _forbid(message: str):
    raise HTTPException(status.HTTP_403_FORBIDDEN, message)


# ---- who is what on a paper ------------------------------------------------------------------

def camp_role(db: Session, user: User, subject_id: int) -> str | None:
    """'chief', 'additional' or None for this user on this paper."""
    if user.role != ROLE_TEACHER:
        return None
    return db.scalar(select(Assignment.camp_role).where(Assignment.subject_id == subject_id, Assignment.user_id == user.id))


def visible_subject_ids(db: Session, user: User) -> set[int] | None:
    """Papers the user can read. None means all (chairman). Admins see no papers."""
    if user.role == ROLE_CHAIRMAN:
        return None
    if user.role != ROLE_TEACHER:
        return set()
    return set(db.scalars(select(Assignment.subject_id).where(Assignment.user_id == user.id)).all())


def can_read_subject(db: Session, user: User, subject: Subject) -> bool:
    return user.role == ROLE_CHAIRMAN or camp_role(db, user, subject.id) is not None


def require_read(db: Session, user: User, subject: Subject) -> None:
    if user.role == ROLE_ADMIN:
        _forbid("Administrators manage accounts and papers. They do not see question papers, answer sheets or marks.")
    if not can_read_subject(db, user, subject):
        _forbid("You are not on the valuation team for this paper")


def require_prepare(db: Session, user: User, subject: Subject) -> None:
    """Upload the paper and syllabus, build and approve the rubric: the paper's chief only."""
    require_read(db, user, subject)
    role = camp_role(db, user, subject.id)
    if user.role == ROLE_CHAIRMAN:
        _forbid("The chairman has view-only access")
    if role != CAMP_CHIEF:
        _forbid("Only the chief of this paper prepares the question paper and rubric")


def require_valuer(db: Session, user: User, subject: Subject) -> None:
    """Upload and evaluate answer sheets: additionals of this paper only."""
    require_read(db, user, subject)
    if user.role == ROLE_CHAIRMAN:
        _forbid("The chairman has view-only access")
    if camp_role(db, user, subject.id) != CAMP_ADDITIONAL:
        _forbid("Additional examiners valuate answer sheets. Chiefs recheck them.")


# ---- which sheets ----------------------------------------------------------------------------

def valuer_scope(db: Session, user: User, exam: Exam) -> set[int] | None:
    """User ids whose sheets this user may see in the exam. None means all sheets."""
    if user.role == ROLE_CHAIRMAN:
        return None
    role = camp_role(db, user, exam.subject_id)
    if role == CAMP_ADDITIONAL:
        return {user.id}
    if role == CAMP_CHIEF:
        # a chief's group: additionals who report to them, plus additionals not yet placed under any chief
        rows = db.scalars(select(Assignment).where(Assignment.subject_id == exam.subject_id, Assignment.camp_role == CAMP_ADDITIONAL)).all()
        return {a.user_id for a in rows if a.chief_id in (user.id, None)}
    return set()


def can_read_sheet(db: Session, user: User, sheet: AnswerSheet) -> bool:
    scope = valuer_scope(db, user, sheet.exam)
    return scope is None or sheet.uploaded_by in scope


def require_sheet_read(db: Session, user: User, sheet: AnswerSheet) -> None:
    require_read(db, user, sheet.exam.subject)
    if not can_read_sheet(db, user, sheet):
        _forbid("This answer sheet belongs to another examiner's group")


def require_sheet_valuer(db: Session, user: User, sheet: AnswerSheet) -> None:
    """The additional who uploaded the sheet, and only until a chief has rechecked it."""
    require_valuer(db, user, sheet.exam.subject)
    if sheet.uploaded_by != user.id:
        _forbid("Only the examiner who valuated this sheet can change it")
    if sheet.rechecked_at is not None:
        _forbid("The chief has rechecked this sheet, so it is locked. Ask the chief to reopen it.")


def require_sheet_chief(db: Session, user: User, sheet: AnswerSheet) -> None:
    """A chief who is responsible for the sheet's valuer."""
    require_read(db, user, sheet.exam.subject)
    if user.role == ROLE_CHAIRMAN:
        _forbid("The chairman has view-only access")
    if camp_role(db, user, sheet.exam.subject_id) != CAMP_CHIEF:
        _forbid("Only a chief rechecks answer sheets")
    if not can_read_sheet(db, user, sheet):
        _forbid("This answer sheet belongs to another chief's group")


# ---- exam helpers ----------------------------------------------------------------------------

def get_exam_for(db: Session, user: User, exam_id: int, write: bool = False) -> Exam:
    """Load an exam the user may read; with write=True, one they may prepare (their paper's chief)."""
    exam = db.get(Exam, exam_id)
    if exam is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Exam not found")
    (require_prepare if write else require_read)(db, user, exam.subject)
    return exam


def exam_caps(db: Session, user: User, exam: Exam) -> dict:
    """What this user can do on this exam, for the UI. The server still enforces every action."""
    role = camp_role(db, user, exam.subject_id)
    return {"my_role": role, "can_prepare": role == CAMP_CHIEF, "can_valuate": role == CAMP_ADDITIONAL,
            "can_recheck": role == CAMP_CHIEF, "view_only": user.role == ROLE_CHAIRMAN}


def sheet_caps(db: Session, user: User, sheet: AnswerSheet) -> dict:
    role = camp_role(db, user, sheet.exam.subject_id)
    return {"can_edit": role == CAMP_ADDITIONAL and sheet.uploaded_by == user.id and sheet.rechecked_at is None,
            "can_recheck": role == CAMP_CHIEF and can_read_sheet(db, user, sheet)}


def require_role(user: User, *roles: str) -> None:
    if user.role not in roles:
        _forbid("Your role cannot do this")
