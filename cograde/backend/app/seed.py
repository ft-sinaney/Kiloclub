"""Create the demo organisation. Usage:  python -m app.seed [--reset]

Principal (chief) -> 2 departments (HODs) -> 4 classes -> subjects -> teachers.
Every demo account uses the password printed below. Change them before any real use.
"""
from __future__ import annotations

import sys

from sqlalchemy import select

from . import config
from .db import Base, SessionLocal, engine
from .models import Department, Program, Subject, TeacherSubject, User
from .security import hash_password

DEMO_PASSWORD = "cograde123"


def seed(reset: bool = False) -> None:
    if reset:
        Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    db = SessionLocal()
    try:
        if db.scalar(select(User).limit(1)):
            print("Database already has users; use --reset to start over.")
            return
        pw = hash_password(DEMO_PASSWORD)
        db.add(User(name="Dr. Meera Nair (Principal)", email="principal@cograde.test", password_hash=pw, role="chief"))
        cs, com = Department(name="Computer Science"), Department(name="Commerce")
        db.add_all([cs, com])
        db.flush()
        db.add_all([
            User(name="Prof. Rajan Menon (HOD, CS)", email="hod.cs@cograde.test", password_hash=pw, role="hod", department_id=cs.id),
            User(name="Prof. Latha Pillai (HOD, Commerce)", email="hod.commerce@cograde.test", password_hash=pw, role="hod", department_id=com.id),
        ])
        progs = {n: Program(name=n, department_id=d.id) for n, d in
                 [("BSc CS", cs), ("BCA", cs), ("BCom CA", com), ("BCom Finance", com)]}
        db.add_all(progs.values())
        db.flush()
        subs = {
            "os": Subject(name="Operating Systems", code="BCA301", semester=3, program_id=progs["BCA"].id),
            "ds": Subject(name="Data Structures", code="CS302", semester=3, program_id=progs["BSc CS"].id),
            "fa": Subject(name="Financial Accounting", code="BCA-FA2", semester=2, program_id=progs["BCom CA"].id),
            "cf": Subject(name="Corporate Finance", code="BCF405", semester=4, program_id=progs["BCom Finance"].id),
        }
        db.add_all(subs.values())
        db.flush()
        teachers = {
            "anupama": ("Anupama M", cs, ["os"]),
            "joseph": ("Joseph Thomas", cs, ["os"]),       # shares Operating Systems with Anupama
            "divya": ("Divya Krishnan", cs, ["ds"]),
            "suresh": ("Suresh Babu", com, ["fa"]),
            "nisha": ("Nisha Varghese", com, ["cf"]),
        }
        for key, (name, dept, subject_keys) in teachers.items():
            t = User(name=name, email=f"{key}@cograde.test", password_hash=pw, role="teacher", department_id=dept.id)
            db.add(t)
            db.flush()
            for sk in subject_keys:
                db.add(TeacherSubject(teacher_id=t.id, subject_id=subs[sk].id))
        db.commit()
        print(f"Seeded. All demo accounts use password: {DEMO_PASSWORD}")
        for email in ["principal", "hod.cs", "hod.commerce", "anupama", "joseph", "divya", "suresh", "nisha"]:
            print(f"  {email}@cograde.test")
    finally:
        db.close()


if __name__ == "__main__":
    config.ensure_dirs()
    seed(reset="--reset" in sys.argv)
