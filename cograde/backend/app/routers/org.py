"""Accounts and the paper catalog (admin). Departments -> classes -> papers (subjects).

The admin creates users (admin, chairman, teacher) and the catalog. Who works on which paper is decided by the
chairman in camp.py, not here.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..access import camp_role, require_role, visible_subject_ids
from ..db import get_db
from ..models import (
    CAMP_ADDITIONAL, CAMP_CHIEF, ROLE_ADMIN, ROLE_CHAIRMAN, ROLE_TEACHER, ROLES, Assignment, Department, Program, Subject, User,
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
        "chiefs": [{"id": u.id, "name": u.name} for a, u in rows if a.camp_role == CAMP_CHIEF],
        "additionals": [{"id": u.id, "name": u.name} for a, u in rows if a.camp_role == CAMP_ADDITIONAL],
    }


@router.get("/catalog")
def catalog(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Departments -> classes -> papers, with the team on each paper. Admin and chairman."""
    require_role(user, ROLE_ADMIN, ROLE_CHAIRMAN)
    return [
        {"id": d.id, "name": d.name,
         "programs": [{"id": p.id, "name": p.name, "subjects": [subject_out(db, user, s) for s in p.subjects]} for p in d.programs]}
        for d in db.scalars(select(Department).order_by(Department.name)).all()
    ]


@router.get("/subjects")
def subjects(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Papers the user works on (admin: all papers, for catalog work)."""
    q = select(Subject).order_by(Subject.name)
    if user.role == ROLE_ADMIN:
        pass
    else:
        ids = visible_subject_ids(db, user)
        if ids is not None:
            q = q.where(Subject.id.in_(ids or {-1}))
    return [subject_out(db, user, s) for s in db.scalars(q).all()]


@router.get("/users")
def list_users(user: User = Depends(current_user), db: Session = Depends(get_db)):
    require_role(user, ROLE_ADMIN)
    return [{**user_out(u), "active": u.active} for u in db.scalars(select(User).order_by(User.role, User.name)).all()]


class UserIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    email: str = Field(min_length=5, max_length=200)
    password: str = Field(min_length=8, max_length=72)
    role: str
    department_id: int | None = None


@router.post("/users", status_code=201)
def create_user(body: UserIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    require_role(user, ROLE_ADMIN)
    if body.role not in ROLES:
        raise HTTPException(422, f"Role must be one of: {', '.join(ROLES)}")
    if "@" not in body.email:
        raise HTTPException(422, "Enter a valid email address")
    if body.department_id is not None and db.get(Department, body.department_id) is None:
        raise HTTPException(422, "Unknown department")
    new = User(name=body.name.strip(), email=body.email.strip().lower(), password_hash=hash_password(body.password),
               role=body.role, department_id=body.department_id)
    db.add(new)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "That email is already registered")
    audit(db, user, "user.create", f"user:{new.id}", role=new.role)
    db.commit()
    return user_out(new)


class UserPatch(BaseModel):
    active: bool


@router.patch("/users/{user_id}")
def set_active(user_id: int, body: UserPatch, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Disable or re-enable an account (accounts are never deleted: marks and audit entries refer to them)."""
    require_role(user, ROLE_ADMIN)
    target = db.get(User, user_id)
    if target is None:
        raise HTTPException(404, "User not found")
    if target.id == user.id and not body.active:
        raise HTTPException(409, "You cannot disable your own account")
    target.active = body.active
    audit(db, user, "user.active", f"user:{target.id}", active=body.active)
    db.commit()
    return {**user_out(target), "active": target.active}


class NameIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)


@router.post("/departments", status_code=201)
def create_department(body: NameIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    require_role(user, ROLE_ADMIN)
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
    require_role(user, ROLE_ADMIN)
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
    require_role(user, ROLE_ADMIN)
    prog = db.get(Program, body.program_id)
    if prog is None:
        raise HTTPException(422, "Unknown class")
    sub = Subject(name=body.name.strip(), code=body.code.strip(), semester=body.semester, program_id=prog.id)
    db.add(sub)
    db.commit()
    return subject_out(db, user, sub)


@router.get("/summary")
def admin_summary(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Counts only. Admins never see exam content or marks."""
    require_role(user, ROLE_ADMIN)
    by_role = dict(db.execute(select(User.role, func.count()).where(User.active.is_(True)).group_by(User.role)).all())
    subjects_n = db.scalar(select(func.count()).select_from(Subject)) or 0
    staffed = db.scalar(select(func.count(func.distinct(Assignment.subject_id))).where(Assignment.camp_role == CAMP_CHIEF)) or 0
    return {"users": {r: by_role.get(r, 0) for r in ROLES}, "papers": subjects_n, "papers_with_chief": staffed,
            "unassigned_teachers": db.scalar(select(func.count()).select_from(User).where(
                User.role == ROLE_TEACHER, User.active.is_(True), ~User.id.in_(select(Assignment.user_id)))) or 0}
