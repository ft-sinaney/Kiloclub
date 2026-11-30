"""Organisation structure: departments, HODs, programs, subjects, teachers.

chief: creates departments and HOD accounts (setup only; otherwise view-only)
hod:   creates programs, subjects, teacher accounts and teacher<->subject assignments in their department
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..access import ROLE_CHIEF, ROLE_HOD, ROLE_TEACHER, can_write_subject, require_role, visible_subject_ids
from ..db import get_db
from ..models import Department, Program, Subject, TeacherSubject, User
from ..security import current_user, hash_password
from ..serializers import user_out

router = APIRouter(prefix="/api/org", tags=["organisation"])


def _subject_out(db: Session, user: User, s: Subject) -> dict:
    teachers = db.scalars(select(User).join(TeacherSubject, TeacherSubject.teacher_id == User.id).where(TeacherSubject.subject_id == s.id)).all()
    return {"id": s.id, "name": s.name, "code": s.code, "semester": s.semester, "program_id": s.program_id,
            "program": s.program.name, "department_id": s.program.department_id, "department": s.program.department.name,
            "can_write": can_write_subject(db, user, s), "teachers": [{"id": t.id, "name": t.name} for t in teachers]}


@router.get("/tree")
def tree(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Departments -> programs -> subjects the caller may see."""
    ids = visible_subject_ids(db, user)
    out = []
    for dept in db.scalars(select(Department).order_by(Department.name)).all():
        hods = db.scalars(select(User).where(User.role == ROLE_HOD, User.department_id == dept.id)).all()
        if user.role == ROLE_HOD and dept.id != user.department_id:
            continue
        progs = []
        for p in dept.programs:
            subs = [_subject_out(db, user, s) for s in p.subjects if ids is None or s.id in ids]
            if user.role == ROLE_TEACHER and not subs:
                continue
            progs.append({"id": p.id, "name": p.name, "subjects": subs})
        if user.role == ROLE_TEACHER and not progs:
            continue
        out.append({"id": dept.id, "name": dept.name, "hods": [{"id": h.id, "name": h.name, "email": h.email} for h in hods], "programs": progs})
    return out


@router.get("/subjects")
def subjects(user: User = Depends(current_user), db: Session = Depends(get_db)):
    ids = visible_subject_ids(db, user)
    q = select(Subject)
    if ids is not None:
        q = q.where(Subject.id.in_(ids or {-1}))
    return [_subject_out(db, user, s) for s in db.scalars(q.order_by(Subject.name)).all()]


@router.get("/teachers")
def teachers(user: User = Depends(current_user), db: Session = Depends(get_db)):
    require_role(user, ROLE_CHIEF, ROLE_HOD)
    q = select(User).where(User.role == ROLE_TEACHER)
    if user.role == ROLE_HOD:
        q = q.where(User.department_id == user.department_id)
    return [user_out(u) for u in db.scalars(q.order_by(User.name)).all()]


class DepartmentIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)


@router.post("/departments", status_code=201)
def create_department(body: DepartmentIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    require_role(user, ROLE_CHIEF)
    dept = Department(name=body.name.strip())
    db.add(dept)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "A department with that name already exists")
    return {"id": dept.id, "name": dept.name}


class UserIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    email: str = Field(min_length=5, max_length=200)
    password: str = Field(min_length=8, max_length=72)
    department_id: int | None = None


@router.post("/users", status_code=201)
def create_user(body: UserIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Chief creates an HOD (needs department_id). HOD creates a teacher in their own department."""
    require_role(user, ROLE_CHIEF, ROLE_HOD)
    if user.role == ROLE_CHIEF:
        role, dept_id = ROLE_HOD, body.department_id
        if dept_id is None or db.get(Department, dept_id) is None:
            raise HTTPException(422, "Choose a department for the new HOD")
    else:
        role, dept_id = ROLE_TEACHER, user.department_id
    if "@" not in body.email:
        raise HTTPException(422, "Enter a valid email address")
    new = User(name=body.name.strip(), email=body.email.strip().lower(), password_hash=hash_password(body.password),
               role=role, department_id=dept_id)
    db.add(new)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "That email is already registered")
    return user_out(new)


class ProgramIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)


@router.post("/programs", status_code=201)
def create_program(body: ProgramIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    require_role(user, ROLE_HOD)
    prog = Program(name=body.name.strip(), department_id=user.department_id)
    db.add(prog)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "That class already exists in your department")
    return {"id": prog.id, "name": prog.name}


class SubjectIn(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    code: str = Field(default="", max_length=40)
    semester: int = Field(default=1, ge=1, le=12)
    program_id: int


@router.post("/subjects", status_code=201)
def create_subject(body: SubjectIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    require_role(user, ROLE_HOD)
    prog = db.get(Program, body.program_id)
    if prog is None or prog.department_id != user.department_id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "That class is not in your department")
    sub = Subject(name=body.name.strip(), code=body.code.strip(), semester=body.semester, program_id=prog.id)
    db.add(sub)
    db.commit()
    return _subject_out(db, user, sub)


class AssignIn(BaseModel):
    teacher_id: int


def _hod_subject(db: Session, user: User, subject_id: int) -> Subject:
    require_role(user, ROLE_HOD)
    sub = db.get(Subject, subject_id)
    if sub is None or sub.program.department_id != user.department_id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "That subject is not in your department")
    return sub


@router.post("/subjects/{subject_id}/teachers", status_code=201)
def assign_teacher(subject_id: int, body: AssignIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    sub = _hod_subject(db, user, subject_id)
    teacher = db.get(User, body.teacher_id)
    if teacher is None or teacher.role != ROLE_TEACHER or teacher.department_id != user.department_id:
        raise HTTPException(422, "Choose a teacher from your department")
    if db.get(TeacherSubject, (teacher.id, sub.id)) is None:
        db.add(TeacherSubject(teacher_id=teacher.id, subject_id=sub.id))
        db.commit()
    return _subject_out(db, user, sub)


@router.delete("/subjects/{subject_id}/teachers/{teacher_id}")
def unassign_teacher(subject_id: int, teacher_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    sub = _hod_subject(db, user, subject_id)
    link = db.get(TeacherSubject, (teacher_id, sub.id))
    if link:
        db.delete(link)
        db.commit()
    return _subject_out(db, user, sub)
