"""A database created by the principal / HOD / teacher version must upgrade cleanly. Runs in its own process and database."""
import os
import subprocess
import sys
import tempfile
import textwrap

SCRIPT = textwrap.dedent('''
    from sqlalchemy import text
    from app.db import Base, SessionLocal, engine
    from app import main
    from app.models import Assignment, Exam, User

    with engine.begin() as c:  # the legacy shape of the two tables that changed: no staff_id, no paper_number
        c.execute(text("CREATE TABLE users (id INTEGER PRIMARY KEY, name VARCHAR(120), email VARCHAR(200) UNIQUE, password_hash VARCHAR(200), "
                       "role VARCHAR(20), department_id INTEGER, active BOOLEAN)"))
        c.execute(text("CREATE TABLE exams (id INTEGER PRIMARY KEY, subject_id INTEGER, title VARCHAR(160), created_by INTEGER, created_at DATETIME, "
                       "qp_text TEXT, syllabus_text TEXT, qp_pages JSON, syllabus_pages JSON, status VARCHAR(30), rubric_source VARCHAR(30), "
                       "rubric_version INTEGER, rubric_approved_by INTEGER, rubric_approved_at DATETIME)"))
    Base.metadata.create_all(engine)  # creates every other table; leaves the two legacy ones alone
    with engine.begin() as c:
        c.execute(text("INSERT INTO departments (id, name) VALUES (1, 'CS')"))
        c.execute(text("INSERT INTO programs (id, name, department_id) VALUES (1, 'BCA', 1)"))
        c.execute(text("INSERT INTO subjects (id, name, code, semester, program_id) VALUES (1, 'OS', 'X1', 1, 1)"))
        for i, (n, role) in enumerate([("Principal", "chief"), ("Old HOD", "hod"), ("Old Teacher", "teacher")], start=1):
            c.execute(text("INSERT INTO users (id, name, email, password_hash, role, active) VALUES (:i, :n, :e, 'x', :r, 1)"),
                      {"i": i, "n": n, "e": f"u{i}@x.test", "r": role})
        c.execute(text("CREATE TABLE teacher_subjects (teacher_id INTEGER, subject_id INTEGER, PRIMARY KEY (teacher_id, subject_id))"))
        c.execute(text("INSERT INTO teacher_subjects VALUES (3, 1)"))
        c.execute(text("INSERT INTO exams (id, subject_id, title, created_by, created_at, qp_text, syllabus_text, qp_pages, syllabus_pages, status, rubric_source, rubric_version) "
                       "VALUES (1, 1, 'Old exam', 3, CURRENT_TIMESTAMP, '', '', '[]', '[]', 'draft', '', 0)"))
    for _ in range(2):   # running twice must be harmless
        main._add_missing_columns(); main._migrate_legacy_roles(); main._backfill_ids()
    db = SessionLocal()
    roles = {u.name: (u.role, u.staff_id) for u in db.query(User).all()}
    assert roles["Principal"][0] == "chairman" and roles["Principal"][1].startswith("CHM-"), roles
    assert roles["Old HOD"][0] == "teacher" and roles["Old Teacher"][0] == "teacher"
    assert len({v[1] for v in roles.values()}) == 3
    a = db.query(Assignment).one()
    assert (a.user_id, a.subject_id, a.camp_role, a.chief_id) == (3, 1, "additional", None)
    assert db.query(Exam).one().paper_number == "QP-0001"
    print("migrated")
''')


def test_legacy_database_upgrades():
    env = {**os.environ, "COGRADE_DATA_DIR": tempfile.mkdtemp(prefix="cograde-mig-"), "COGRADE_AI": "local"}
    env.pop("COGRADE_DATABASE_URL", None)
    r = subprocess.run([sys.executable, "-c", SCRIPT], env=env, capture_output=True, text=True, cwd=os.path.dirname(os.path.dirname(__file__)))
    assert r.returncode == 0 and "migrated" in r.stdout, r.stderr[-1500:]
