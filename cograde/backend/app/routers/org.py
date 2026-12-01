"""Accounts and the catalog.

admin       manages teacher accounts and appoints ONE teacher as the chairperson. That is all.
chairman    creates departments, classes and subjects, then exams (exams.py) and the team (camp.py).
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..access import require_role
from ..db import get_db
from ..ids import clean_code, next_staff_id
from ..models import (
    CAMP_ADDITIONAL, CAMP_CHIEF, ROLE_ADMIN, ROLE_CHAIRMAN, ROLE_TEACHER, Department, Program, Subject, User,
)
from ..routers.exams import audit
from ..security import current_user, hash_password
from ..serializers import user_out

router = APIRouter(prefix="/api/org", tags=["organisation"])


def subject_out(s: Subject) -> dict:
    return {"id": s.id, "name": s.name, "code": s.code, "semester": s.semester, "program_id": s.program_id,
            "program": s.program.name, "department_id": s.program.department_id, "department": s.program.department.name}


def teacher_row(u: User) -> dict:
    return {**user_out(u), "active": u.active, "camp_role": u.camp_role, "chief_code": u.chief_code}


# ---- admin: teacher accounts, and appointing the chairperson ----------------------------------

@router.get("/teachers")
def list_teachers(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Every teacher account, including the current chairperson."""
    require_role(user, ROLE_ADMIN)
    q = select(User).where(User.role.in_([ROLE_TEACHER, ROLE_CHAIRMAN])).order_by(User.name)
    return [teacher_row(u) for u in db.scalars(q).all()]


class AccountIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    email: str = Field(min_length=5, max_length=200)
    password: str = Field(min_length=8, max_length=72)
    department_id: int | None = None
    staff_id: str | None = None


@router.post("/teachers", status_code=201)
def create_teacher(body: AccountIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    require_role(user, ROLE_ADMIN)
    if "@" not in body.email:
        raise HTTPException(422, "Enter a valid email address")
    if body.department_id is not None and db.get(Department, body.department_id) is None:
        raise HTTPException(422, "Unknown department")
    try:
        staff_id = clean_code(body.staff_id, "Staff ID") if body.staff_id else next_staff_id(db, ROLE_TEACHER)
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    if db.scalar(select(User.id).where(func.lower(User.staff_id) == staff_id.lower())):
        raise HTTPException(status.HTTP_409_CONFLICT, f"Staff ID {staff_id} is already in use")
    new = User(name=body.name.strip(), email=body.email.strip().lower(), staff_id=staff_id,
               password_hash=hash_password(body.password), role=ROLE_TEACHER, department_id=body.department_id)
    db.add(new)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "That email is already registered")
    audit(db, user, "teacher.create", f"user:{new.id}", staff_id=staff_id)
    db.commit()
    return teacher_row(new)


class ActivePatch(BaseModel):
    active: bool


@router.patch("/users/{user_id}")
def set_active(user_id: int, body: ActivePatch, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Disable or re-enable a teacher. Accounts are never deleted: marks and the audit trail refer to them."""
    require_role(user, ROLE_ADMIN)
    target = db.get(User, user_id)
    if target is None or target.role == ROLE_ADMIN:
        raise HTTPException(404, "Teacher not found")
    target.active = body.active
    audit(db, user, "user.active", f"user:{target.id}", active=body.active)
    db.commit()
    return teacher_row(target)


class AppointIn(BaseModel):
    user_id: int


@router.post("/chairman")
def appoint_chairman(body: AppointIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Make one teacher the chairperson. There is only ever one: appointing another returns the previous one to
    being an ordinary teacher. The teacher must not already be a chief or an additional."""
    require_role(user, ROLE_ADMIN)
    target = db.get(User, body.user_id)
    if target is None or target.role not in (ROLE_TEACHER, ROLE_CHAIRMAN) or not target.active:
        raise HTTPException(422, "Choose an active teacher")
    if target.camp_role is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, f"{target.name} is already a {target.camp_role}. The chairperson cannot also be a chief or an additional.")
    for old in db.scalars(select(User).where(User.role == ROLE_CHAIRMAN, User.id != target.id)).all():
        old.role = ROLE_TEACHER
    target.role = ROLE_CHAIRMAN
    audit(db, user, "chairman.appoint", f"user:{target.id}")
    db.commit()
    return teacher_row(target)


@router.get("/summary")
def admin_summary(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Counts only. Admins never see exam content or marks."""
    require_role(user, ROLE_ADMIN)
    by_role = dict(db.execute(select(User.role, func.count()).where(User.active.is_(True)).group_by(User.role)).all())
    chair = db.scalar(select(User).where(User.role == ROLE_CHAIRMAN))
    return {"teachers": by_role.get(ROLE_TEACHER, 0) + by_role.get(ROLE_CHAIRMAN, 0), "chairman": teacher_row(chair) if chair else None,
            "chiefs": db.scalar(select(func.count()).select_from(User).where(User.camp_role == CAMP_CHIEF)) or 0,
            "additionals": db.scalar(select(func.count()).select_from(User).where(User.camp_role == CAMP_ADDITIONAL)) or 0}


# ---- chairman: the catalog ---------------------------------------------------------------------

@router.get("/catalog")
def catalog(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Departments -> classes -> subjects."""
    require_role(user, ROLE_CHAIRMAN)
    return [
        {"id": d.id, "name": d.name,
         "programs": [{"id": p.id, "name": p.name, "subjects": [subject_out(s) for s in p.subjects]} for p in d.programs]}
        for d in db.scalars(select(Department).order_by(Department.name)).all()
    ]


@router.get("/subjects")
def subjects(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """All subjects, for the chairperson creating exams. Nobody else needs the list."""
    if user.role != ROLE_CHAIRMAN:
        return []
    return [subject_out(s) for s in db.scalars(select(Subject).order_by(Subject.name)).all()]


class NameIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)


@router.post("/departments", status_code=201)
def create_department(body: NameIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    require_role(user, ROLE_CHAIRMAN)
    dept = Department(name=body.name.strip())
    db.add(dept)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "A department with that name already exists")
    return {"id": dept.id, "name": dept.name}


class ProgramIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    department_id: int


@router.post("/programs", status_code=201)
def create_program(body: ProgramIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    require_role(user, ROLE_CHAIRMAN)
    if db.get(Department, body.department_id) is None:
        raise HTTPException(422, "Unknown department")
    prog = Program(name=body.name.strip(), department_id=body.department_id)
    db.add(prog)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "That class already exists in the department")
    return {"id": prog.id, "name": prog.name}


class SubjectIn(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    code: str = Field(default="", max_length=40)
    semester: int = Field(default=1, ge=1, le=12)
    program_id: int


@router.post("/subjects", status_code=201)
def create_subject(body: SubjectIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    require_role(user, ROLE_CHAIRMAN)
    prog = db.get(Program, body.program_id)
    if prog is None:
        raise HTTPException(422, "Unknown class")
    code = body.code.strip()
    if code and db.scalar(select(Subject.id).where(func.lower(Subject.code) == code.lower())):
        raise HTTPException(status.HTTP_409_CONFLICT, f"Subject code {code} is already used")
    sub = Subject(name=body.name.strip(), code=code, semester=body.semester, program_id=prog.id)
    db.add(sub)
    db.commit()
    return subject_out(sub)
