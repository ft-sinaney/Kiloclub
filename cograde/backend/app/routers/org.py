"""Accounts and the paper catalog.

admin       creates (and disables) chairperson accounts. Nothing else.
chairman    creates departments, classes, papers (subjects) and teacher accounts. The team for each paper is
            assigned in camp.py; exams are created in exams.py.

Every person gets a unique staff ID (auto-generated like TCH-0007, or typed by the chairman/admin).
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..access import camp_role, require_role, visible_subject_ids
from ..db import get_db
from ..ids import clean_code, next_staff_id
from ..models import (
    CAMP_ADDITIONAL, CAMP_CHIEF, ROLE_ADMIN, ROLE_CHAIRMAN, ROLE_TEACHER, Assignment, Department, Program, Subject, User,
)
from ..routers.exams import audit
from ..security import current_user, hash_password
from ..serializers import user_out

router = APIRouter(prefix="/api/org", tags=["organisation"])


def subject_out(db: Session, user: User, s: Subject) -> dict:
    rows = db.execute(select(Assignment, User).join(User, User.id == Assignment.user_id).where(Assignment.subject_id == s.id)).all()
    return {
        "id": s.id, "name": s.name, "code": s.code, "semester": s.semester, "program_id": s.program_id,
        "program": s.program.name, "department_id": s.program.department_id, "department": s.program.department.name,
        "my_role": camp_role(db, user, s.id),
        "chiefs": [{"id": u.id, "name": u.name, "staff_id": u.staff_id} for a, u in rows if a.camp_role == CAMP_CHIEF],
        "additionals": [{"id": u.id, "name": u.name, "staff_id": u.staff_id} for a, u in rows if a.camp_role == CAMP_ADDITIONAL],
    }


def _new_user(db: Session, creator: User, body: "AccountIn", role: str) -> User:
    if "@" not in body.email:
        raise HTTPException(422, "Enter a valid email address")
    if body.department_id is not None and db.get(Department, body.department_id) is None:
        raise HTTPException(422, "Unknown department")
    try:
        staff_id = clean_code(body.staff_id, "Staff ID") if body.staff_id else next_staff_id(db, role)
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    if db.scalar(select(User.id).where(func.lower(User.staff_id) == staff_id.lower())):
        raise HTTPException(status.HTTP_409_CONFLICT, f"Staff ID {staff_id} is already in use")
    new = User(name=body.name.strip(), email=body.email.strip().lower(), staff_id=staff_id,
               password_hash=hash_password(body.password), role=role, department_id=body.department_id)
    db.add(new)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "That email is already registered")
    audit(db, creator, "user.create", f"user:{new.id}", role=role, staff_id=staff_id)
    db.commit()
    return new


class AccountIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    email: str = Field(min_length=5, max_length=200)
    password: str = Field(min_length=8, max_length=72)
    department_id: int | None = None
    staff_id: str | None = None


# ---- admin: chairpersons only -----------------------------------------------------------------

@router.get("/chairmen")
def list_chairmen(user: User = Depends(current_user), db: Session = Depends(get_db)):
    require_role(user, ROLE_ADMIN)
    return [{**user_out(u), "active": u.active} for u in db.scalars(select(User).where(User.role == ROLE_CHAIRMAN).order_by(User.name)).all()]


@router.post("/chairmen", status_code=201)
def create_chairman(body: AccountIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    require_role(user, ROLE_ADMIN)
    return user_out(_new_user(db, user, body, ROLE_CHAIRMAN))


class ActivePatch(BaseModel):
    active: bool


@router.patch("/users/{user_id}")
def set_active(user_id: int, body: ActivePatch, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Disable or re-enable an account. The admin handles chairpersons, the chairman handles teachers.
    Accounts are never deleted: marks and the audit trail refer to them."""
    require_role(user, ROLE_ADMIN, ROLE_CHAIRMAN)
    target = db.get(User, user_id)
    allowed = ROLE_CHAIRMAN if user.role == ROLE_ADMIN else ROLE_TEACHER
    if target is None or target.role != allowed:
        raise HTTPException(404 if target is None else 403,
                            "User not found" if target is None else f"You can only change {allowed} accounts")
    if target.id == user.id:
        raise HTTPException(409, "You cannot disable your own account")
    target.active = body.active
    audit(db, user, "user.active", f"user:{target.id}", active=body.active)
    db.commit()
    return {**user_out(target), "active": target.active}


@router.get("/summary")
def admin_summary(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Counts only. Admins never see exam content or marks."""
    require_role(user, ROLE_ADMIN)
    by_role = dict(db.execute(select(User.role, func.count()).where(User.active.is_(True)).group_by(User.role)).all())
    return {"chairmen": by_role.get(ROLE_CHAIRMAN, 0), "teachers": by_role.get(ROLE_TEACHER, 0), "admins": by_role.get(ROLE_ADMIN, 0)}


# ---- chairman: catalog and teachers -----------------------------------------------------------

@router.get("/catalog")
def catalog(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Departments -> classes -> papers, with the team on each paper."""
    require_role(user, ROLE_CHAIRMAN)
    return [
        {"id": d.id, "name": d.name,
         "programs": [{"id": p.id, "name": p.name, "subjects": [subject_out(db, user, s) for s in p.subjects]} for p in d.programs]}
        for d in db.scalars(select(Department).order_by(Department.name)).all()
    ]


@router.get("/subjects")
def subjects(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Papers (subjects) the user can work with: the chairman sees all, chiefs and additionals their own."""
    if user.role == ROLE_ADMIN:
        return []
    q = select(Subject).order_by(Subject.name)
    ids = visible_subject_ids(db, user)
    if ids is not None:
        q = q.where(Subject.id.in_(ids or {-1}))
    return [subject_out(db, user, s) for s in db.scalars(q).all()]


@router.post("/teachers", status_code=201)
def create_teacher(body: AccountIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Add a teacher to the pool the chairman assigns chiefs and additionals from."""
    require_role(user, ROLE_CHAIRMAN)
    return user_out(_new_user(db, user, body, ROLE_TEACHER))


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
    return subject_out(db, user, sub)
