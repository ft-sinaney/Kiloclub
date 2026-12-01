"""A database created by the previous version (no camp columns, exam dates or chiefs) must upgrade in place.
Runs in its own process and database."""
import os
import subprocess
import sys
import tempfile
import textwrap

SCRIPT = textwrap.dedent('''
    from sqlalchemy import inspect, text
    from app.db import Base, SessionLocal, engine
    from app import main
    from app.models import Exam, User

    with engine.begin() as c:  # the previous shape of the two tables that changed
        c.execute(text("CREATE TABLE users (id INTEGER PRIMARY KEY, name VARCHAR(120), email VARCHAR(200) UNIQUE, password_hash VARCHAR(200), "
                       "role VARCHAR(20), department_id INTEGER, active BOOLEAN, staff_id VARCHAR(20))"))
        c.execute(text("CREATE TABLE exams (id INTEGER PRIMARY KEY, subject_id INTEGER, title VARCHAR(160), paper_number VARCHAR(40), created_by INTEGER, "
                       "created_at DATETIME, qp_text TEXT, syllabus_text TEXT, qp_pages JSON, syllabus_pages JSON, status VARCHAR(30), "
                       "rubric_source VARCHAR(30), rubric_version INTEGER, rubric_approved_by INTEGER, rubric_approved_at DATETIME)"))
    Base.metadata.create_all(engine)
    with engine.begin() as c:
        c.execute(text("INSERT INTO departments (id, name) VALUES (1, 'CS')"))
        c.execute(text("INSERT INTO programs (id, name, department_id) VALUES (1, 'BCA', 1)"))
        c.execute(text("INSERT INTO subjects (id, name, code, semester, program_id) VALUES (1, 'OS', 'X1', 3, 1)"))
        c.execute(text("INSERT INTO users (id, name, email, password_hash, role, active, staff_id) VALUES (1, 'Old Chair', 'a@x.test', 'x', 'chairman', 1, 'CHM-0001')"))
        c.execute(text("INSERT INTO users (id, name, email, password_hash, role, active) VALUES (2, 'No Id Yet', 'b@x.test', 'x', 'teacher', 1)"))
        c.execute(text("INSERT INTO exams (id, subject_id, title, created_by, created_at, qp_text, syllabus_text, qp_pages, syllabus_pages, status, "
                       "rubric_source, rubric_version) VALUES (1, 1, 'Old exam', 1, CURRENT_TIMESTAMP, '', '', '[]', '[]', 'draft', '', 0)"))
    for _ in range(2):   # running twice must be harmless
        main._add_missing_columns(); main._backfill_ids()
    insp = inspect(engine)
    assert {"camp_role", "chief_code", "chief_id"} <= {c["name"] for c in insp.get_columns("users")}
    assert {"chief_id", "semester", "start_date", "end_date"} <= {c["name"] for c in insp.get_columns("exams")}
    db = SessionLocal()
    assert db.get(User, 2).staff_id.startswith("TCH-") and db.get(User, 1).staff_id == "CHM-0001"
    e = db.get(Exam, 1)
    assert e.paper_number == "QP-0001" and e.chief_id is None and e.start_date is None   # the chairperson assigns a chief later
    print("upgraded")
''')


def test_previous_version_database_upgrades():
    env = {**os.environ, "COGRADE_DATA_DIR": tempfile.mkdtemp(prefix="cograde-mig-"), "COGRADE_AI": "local"}
    env.pop("COGRADE_DATABASE_URL", None)
    r = subprocess.run([sys.executable, "-c", SCRIPT], env=env, capture_output=True, text=True, cwd=os.path.dirname(os.path.dirname(__file__)))
    assert r.returncode == 0 and "upgraded" in r.stdout, r.stderr[-1500:]
