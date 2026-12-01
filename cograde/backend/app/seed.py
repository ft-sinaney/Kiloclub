"""Create the demo camp. Usage:  python -m app.seed [--reset]

admin -> accounts and the paper catalog.   chairman -> builds the team for each paper from all teachers.
Per paper: a chief (prepares the paper and rubric, rechecks) and additionals (valuate sheets).
Every demo account uses the password printed below. Change them before any real use.
"""
from __future__ import annotations

import sys

from sqlalchemy import MetaData, select

from . import config
from .db import Base, SessionLocal, engine
from .ids import next_staff_id
from .models import Assignment, Department, Program, Subject, User
from .security import hash_password

DEMO_PASSWORD = "cograde123"


def seed(reset: bool = False) -> None:
    if reset:  # reflect first, so tables left by older versions are dropped too
        meta = MetaData()
        meta.reflect(bind=engine)
        meta.drop_all(bind=engine)
    Base.metadata.create_all(engine)
    db = SessionLocal()
    try:
        if db.scalar(select(User).limit(1)):
            print("Database already has users; use --reset to start over.")
            return
        pw = hash_password(DEMO_PASSWORD)
        cs, com = Department(name="Computer Science"), Department(name="Commerce")
        db.add_all([cs, com])
        db.flush()

        def user(name, email, role, dept=None):
            u = User(name=name, email=f"{email}@cograde.test", password_hash=pw, role=role, department_id=dept.id if dept else None,
                     staff_id=next_staff_id(db, role))
            db.add(u)
            db.flush()
            return u

        user("System Admin", "admin", "admin")
        chairman = user("Dr. Meera Nair (Chairman)", "chairman", "chairman")
        rajan = user("Prof. Rajan Menon", "rajan", "teacher", cs)
        gopal = user("Prof. Gopal Iyer", "gopal", "teacher", cs)
        anupama = user("Anupama M", "anupama", "teacher", cs)
        joseph = user("Joseph Thomas", "joseph", "teacher", cs)
        divya = user("Divya Krishnan", "divya", "teacher", cs)
        user("Suresh Babu", "suresh", "teacher", com)   # in the pool, not yet assigned
        user("Nisha Varghese", "nisha", "teacher", com)  # in the pool, not yet assigned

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

        def assign(subject, teacher, role, chief=None):
            db.add(Assignment(subject_id=subject.id, user_id=teacher.id, camp_role=role,
                              chief_id=chief.id if chief else None, assigned_by=chairman.id))

        # Operating Systems: Rajan is chief; Anupama and Joseph valuate under him
        assign(subs["os"], rajan, "chief")
        assign(subs["os"], anupama, "additional", rajan)
        assign(subs["os"], joseph, "additional", rajan)
        # Data Structures: Gopal is chief; Divya valuates
        assign(subs["ds"], gopal, "chief")
        assign(subs["ds"], divya, "additional", gopal)
        # Financial Accounting and Corporate Finance have no team yet: the chairman assigns one
        db.commit()
        print(f"Seeded. All demo accounts use password: {DEMO_PASSWORD}")
        print("  admin@  chairman@  rajan@ (chief, Operating Systems)  gopal@ (chief, Data Structures)")
        print("  anupama@, joseph@ (additionals, Operating Systems)  divya@ (additional, Data Structures)")
        print("  suresh@, nisha@ (teachers in the pool, unassigned)    all @cograde.test")
    finally:
        db.close()


if __name__ == "__main__":
    config.ensure_dirs()
    seed(reset="--reset" in sys.argv)
