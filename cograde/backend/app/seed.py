"""Create the demo camp. Usage:  python -m app.seed [--reset] [--password YOUR_PASSWORD]

Ten teachers, as in the design: the admin appointed one as chairperson; the chairperson allocated three chiefs
(CHIEF-001..003) and, under them, four additionals, leaving two teachers still in the pool.
Every demo account uses the password printed below. Change them before any real use.
"""
from __future__ import annotations

import os
import sys

from sqlalchemy import MetaData, select

from . import config
from .db import Base, SessionLocal, engine
from .ids import next_chief_code, next_staff_id
from .models import Department, Program, Subject, User
from .security import hash_password

DEMO_PASSWORD = "cograde123"


def seed(reset: bool = False, password: str | None = None) -> None:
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
        password = password or os.environ.get("COGRADE_DEMO_PASSWORD") or DEMO_PASSWORD
        if len(password) < 8 or len(password) > 72:
            raise SystemExit("The password must be 8 to 72 characters.")
        pw = hash_password(password)
        cs, com = Department(name="Computer Science"), Department(name="Commerce")
        db.add_all([cs, com])
        db.flush()

        def person(name, email, role, dept=None):
            u = User(name=name, email=f"{email}@cograde.test", password_hash=pw, role=role,
                     department_id=dept.id if dept else None, staff_id=next_staff_id(db, role))
            db.add(u)
            db.flush()
            return u

        person("System Admin", "admin", "admin")
        meera = person("Dr. Meera Nair", "meera", "teacher", cs)   # appointed chairperson below
        rajan = person("Prof. Rajan Menon", "rajan", "teacher", cs)
        gopal = person("Prof. Gopal Iyer", "gopal", "teacher", cs)
        latha = person("Prof. Latha Pillai", "latha", "teacher", com)
        anupama = person("Anupama M", "anupama", "teacher", cs)
        joseph = person("Joseph Thomas", "joseph", "teacher", cs)
        divya = person("Divya Krishnan", "divya", "teacher", cs)
        hari = person("Hari Prasad", "hari", "teacher", cs)
        person("Suresh Babu", "suresh", "teacher", com)    # still in the pool
        person("Nisha Varghese", "nisha", "teacher", com)  # still in the pool

        meera.role = "chairman"
        for chief in (rajan, gopal, latha):  # chiefs first, each with a unique code
            chief.camp_role, chief.chief_code = "chief", next_chief_code(db)
            db.flush()
        for add, chief in ((anupama, rajan), (joseph, rajan), (divya, gopal), (hari, gopal)):
            add.camp_role, add.chief_id = "additional", chief.id

        progs = {n: Program(name=n, department_id=d.id) for n, d in
                 [("BSc CS", cs), ("BCA", cs), ("BCom CA", com), ("BCom Finance", com)]}
        db.add_all(progs.values())
        db.flush()
        db.add_all([
            Subject(name="Operating Systems", code="BCA301", semester=3, program_id=progs["BCA"].id),
            Subject(name="Data Structures", code="CS302", semester=3, program_id=progs["BSc CS"].id),
            Subject(name="Financial Accounting", code="BCA-FA2", semester=2, program_id=progs["BCom CA"].id),
            Subject(name="Corporate Finance", code="BCF405", semester=4, program_id=progs["BCom Finance"].id),
        ])
        db.commit()
        shown = "the password you gave" if password != DEMO_PASSWORD else DEMO_PASSWORD
        print(f"Seeded. All demo accounts use {('password: ' + shown) if password == DEMO_PASSWORD else shown}   (all @cograde.test)")
        if password == DEMO_PASSWORD:
            print("  NOTE: this is the public default. Fine on your own laptop. Before putting CoGrade on the internet run:")
            print("        python -m app.seed --reset --password 'a-long-password-only-you-know'")
        print("  admin@    meera@ (chairperson)")
        print("  rajan@ = CHIEF-001 (anupama@, joseph@)   gopal@ = CHIEF-002 (divya@, hari@)   latha@ = CHIEF-003 (no additionals yet)")
        print("  suresh@, nisha@: teachers not allocated yet")
    finally:
        db.close()


if __name__ == "__main__":
    config.ensure_dirs()
    pw = sys.argv[sys.argv.index("--password") + 1] if "--password" in sys.argv and sys.argv.index("--password") + 1 < len(sys.argv) else None
    seed(reset="--reset" in sys.argv, password=pw)
