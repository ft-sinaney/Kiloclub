from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from sqlalchemy import inspect, text

from . import config
from .db import Base, engine
from .routers import auth, camp, exams, org, sheets


@asynccontextmanager
async def lifespan(_app: FastAPI):
    Base.metadata.create_all(engine)
    _add_missing_columns()
    _migrate_legacy_roles()
    _backfill_ids()
    yield


NEW_COLUMNS = {
    "users": [("staff_id", "VARCHAR(20)")],
    "exams": [("paper_number", "VARCHAR(40)")],
    "answer_sheets": [("usage", "JSON"), ("rechecked_by", "INTEGER"), ("rechecked_at", "DATETIME"), ("recheck_note", "TEXT DEFAULT ''")],
    "answers": [("original_marks", "FLOAT"), ("recheck_note", "TEXT DEFAULT ''"), ("rechecked_by", "INTEGER"), ("rechecked_at", "DATETIME")],
}


def _add_missing_columns() -> None:
    """Tiny forward-only migration so databases created by an earlier version keep working."""
    insp = inspect(engine)
    for table, cols in NEW_COLUMNS.items():
        have = {c["name"] for c in insp.get_columns(table)}
        with engine.begin() as conn:
            for name, ddl in cols:
                if name not in have:
                    conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}"))


def _backfill_ids() -> None:
    """Give people created before staff IDs existed an ID, and old exams a paper number; then enforce uniqueness."""
    from .db import SessionLocal
    from .ids import next_paper_number, next_staff_id
    from .models import Exam, User

    db = SessionLocal()
    try:
        for u in db.query(User).filter(User.staff_id.is_(None)).order_by(User.id).all():
            u.staff_id = next_staff_id(db, u.role)
            db.flush()
        for e in db.query(Exam).filter(Exam.paper_number.is_(None)).order_by(Exam.id).all():
            e.paper_number = next_paper_number(db)
            db.flush()
        db.commit()
    finally:
        db.close()
    with engine.begin() as conn:
        conn.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS ux_users_staff_id ON users (staff_id)"))
        conn.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS ux_exams_paper_number ON exams (paper_number)"))


def _migrate_legacy_roles() -> None:
    """Databases from the principal / HOD / teacher version: principal -> chairman, HOD -> teacher in the pool,
    and each teacher's subject links -> 'additional' assignments (the chairman then places chiefs)."""
    insp = inspect(engine)
    with engine.begin() as conn:
        roles = set(conn.execute(text("SELECT DISTINCT role FROM users")).scalars())
        if "chief" in roles:
            conn.execute(text("UPDATE users SET role='chairman' WHERE role='chief'"))
        if "hod" in roles:
            conn.execute(text("UPDATE users SET role='teacher' WHERE role='hod'"))
        if insp.has_table("teacher_subjects"):
            conn.execute(text(
                "INSERT OR IGNORE INTO assignments (subject_id, user_id, camp_role, chief_id, assigned_at) "
                "SELECT subject_id, teacher_id, 'additional', NULL, CURRENT_TIMESTAMP FROM teacher_subjects"))
            conn.execute(text("DROP TABLE teacher_subjects"))


app = FastAPI(title="CoGrade", version="0.1.0", lifespan=lifespan)
for r in (auth.router, org.router, camp.router, exams.router, sheets.router):
    app.include_router(r)


@app.get("/api/health")
def health():
    return {"ok": True}


# Serve the built React app (single-process deployment). In development Vite serves it and proxies /api.
if (config.FRONTEND_DIST / "index.html").exists():
    app.mount("/assets", StaticFiles(directory=config.FRONTEND_DIST / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        if path.startswith("api/"):
            return JSONResponse({"detail": "Not found"}, status_code=404)
        candidate = (config.FRONTEND_DIST / path).resolve()
        if path and candidate.is_file() and config.FRONTEND_DIST.resolve() in candidate.parents:
            return FileResponse(candidate)
        return FileResponse(config.FRONTEND_DIST / "index.html")
