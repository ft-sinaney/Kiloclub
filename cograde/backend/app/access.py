"""Role-based access. Every authorization decision in the API goes through here.

Everyone except the admin is a teacher. The admin appoints one teacher as chairman. The chairman allocates other
teachers as chiefs, and as additionals under a chief. Each exam belongs to one chief. A chief, their additionals and
that chief's exams form a "bubble": everyone in the bubble can read the bubble's question papers and rubrics.

                      question paper, rubric     answer sheets seen           marks
  admin               -  (accounts only)         none                         -
  chairman            read all                   all, grouped by dept/class   view-only
  chief               upload, build, approve     the bubble's                 edit; approve a sheet (optional)
  additional          read                       their own                    edit their own, until approved

To change who may do what, change this file. Nothing else decides access.
"""
from __future__ import annotations

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import CAMP_ADDITIONAL, CAMP_CHIEF, ROLE_ADMIN, ROLE_CHAIRMAN, ROLE_TEACHER, AnswerSheet, Exam, User


def _forbid(message: str):
    raise HTTPException(status.HTTP_403_FORBIDDEN, message)


# ---- who is what on an exam ------------------------------------------------------------------

def bubble_chief_id(user: User) -> int | None:
    """The chief whose bubble this user belongs to (a chief heads their own)."""
    if user.role != ROLE_TEACHER:
        return None
    if user.camp_role == CAMP_CHIEF:
        return user.id
    if user.camp_role == CAMP_ADDITIONAL:
        return user.chief_id
    return None


def exam_role(user: User, exam: Exam) -> str | None:
    """'chief' (this exam's chief), 'additional' (under that chief) or None."""
    chief = bubble_chief_id(user)
    if chief is None or exam.chief_id != chief:
        return None
    return user.camp_role


def visible_exam_filter(user: User):
    """A SQLAlchemy condition for the exams the user may read, or None meaning all (chairman)."""
    if user.role == ROLE_CHAIRMAN:
        return None
    chief = bubble_chief_id(user)
    return Exam.chief_id == chief if chief is not None else Exam.id == -1


def require_read(user: User, exam: Exam) -> None:
    if user.role == ROLE_ADMIN:
        _forbid("Administrators manage accounts. They do not see question papers, answer sheets or marks.")
    if user.role != ROLE_CHAIRMAN and exam_role(user, exam) is None:
        _forbid("You are not part of this exam's team")


def require_prepare(user: User, exam: Exam) -> None:
    """Upload the paper and syllabus, build and approve the rubric: the exam's chief only."""
    require_read(user, exam)
    if user.role == ROLE_CHAIRMAN:
        _forbid("The chairperson has view-only access")
    if exam_role(user, exam) != CAMP_CHIEF:
        _forbid("Only the chief of this exam prepares the question paper and rubric")


def require_valuer(user: User, exam: Exam) -> None:
    """Upload and evaluate answer sheets: additionals in this exam's bubble."""
    require_read(user, exam)
    if user.role == ROLE_CHAIRMAN:
        _forbid("The chairperson has view-only access")
    if exam_role(user, exam) != CAMP_ADDITIONAL:
        _forbid("Additional examiners valuate answer sheets. Chiefs review them.")


# ---- which sheets ----------------------------------------------------------------------------

def valuer_scope(db: Session, user: User, exam: Exam) -> set[int] | None:
    """User ids whose sheets this user may see in the exam. None means all sheets."""
    if user.role == ROLE_CHAIRMAN:
        return None
    role = exam_role(user, exam)
    if role == CAMP_ADDITIONAL:
        return {user.id}
    if role == CAMP_CHIEF:
        return set(db.scalars(select(User.id).where(User.camp_role == CAMP_ADDITIONAL, User.chief_id == user.id)).all())
    return set()


def can_read_sheet(db: Session, user: User, sheet: AnswerSheet) -> bool:
    scope = valuer_scope(db, user, sheet.exam)
    return scope is None or sheet.uploaded_by in scope


def require_sheet_read(db: Session, user: User, sheet: AnswerSheet) -> None:
    require_read(user, sheet.exam)
    if not can_read_sheet(db, user, sheet):
        _forbid("This answer sheet belongs to another examiner")


def require_sheet_valuer(db: Session, user: User, sheet: AnswerSheet) -> None:
    """The additional who uploaded the sheet, and only until the chief has approved it."""
    require_valuer(user, sheet.exam)
    if sheet.uploaded_by != user.id:
        _forbid("Only the examiner who valuated this sheet can change it")
    if sheet.rechecked_at is not None:
        _forbid("The chief has approved this sheet, so it is locked. Ask the chief to reopen it.")


def require_sheet_chief(db: Session, user: User, sheet: AnswerSheet) -> None:
    """The chief of the bubble the sheet belongs to."""
    require_read(user, sheet.exam)
    if user.role == ROLE_CHAIRMAN:
        _forbid("The chairperson has view-only access")
    if exam_role(user, sheet.exam) != CAMP_CHIEF:
        _forbid("Only the chief reviews answer sheets")
    if not can_read_sheet(db, user, sheet):
        _forbid("This answer sheet is outside your group")


def require_sheet_editor(db: Session, user: User, sheet: AnswerSheet) -> None:
    """Who may edit answers on a sheet: its examiner, or the chief of its bubble. Neither once it is approved."""
    require_read(user, sheet.exam)
    if user.role == ROLE_CHAIRMAN:
        _forbid("The chairperson has view-only access")
    role = exam_role(user, sheet.exam)
    if role == CAMP_ADDITIONAL:
        require_sheet_valuer(db, user, sheet)
    elif role == CAMP_CHIEF:
        require_sheet_chief(db, user, sheet)
        if sheet.rechecked_at is not None:
            _forbid("This sheet is approved. Reopen it to change anything.")
    else:
        _forbid("You cannot change this sheet")


# ---- exam helpers ----------------------------------------------------------------------------

def get_exam_for(db: Session, user: User, exam_id: int, write: bool = False) -> Exam:
    """Load an exam the user may read; with write=True, one they may prepare (its chief)."""
    exam = db.get(Exam, exam_id)
    if exam is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Exam not found")
    (require_prepare if write else require_read)(user, exam)
    return exam


def exam_caps(user: User, exam: Exam) -> dict:
    """What this user can do on this exam, for the UI. The server still enforces every action."""
    role = exam_role(user, exam)
    return {"my_role": role, "can_prepare": role == CAMP_CHIEF, "can_valuate": role == CAMP_ADDITIONAL,
            "can_recheck": role == CAMP_CHIEF, "view_only": user.role == ROLE_CHAIRMAN}


def sheet_caps(db: Session, user: User, sheet: AnswerSheet) -> dict:
    role = exam_role(user, sheet.exam)
    approved = sheet.rechecked_at is not None
    return {"can_edit": role == CAMP_ADDITIONAL and sheet.uploaded_by == user.id and not approved,
            "can_recheck": role == CAMP_CHIEF and can_read_sheet(db, user, sheet)}


def require_role(user: User, *roles: str) -> None:
    if user.role not in roles:
        _forbid("Your role cannot do this")
