from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from sqlalchemy import inspect, text

from . import config
from .db import Base, engine
from .routers import ai_settings, auth, camp, exams, org, sheets


@asynccontextmanager
async def lifespan(_app: FastAPI):
    Base.metadata.create_all(engine)
    _add_missing_columns()
    _backfill_ids()
    yield


NEW_COLUMNS = {
    "users": [("staff_id", "VARCHAR(20)"), ("camp_role", "VARCHAR(20)"), ("chief_code", "VARCHAR(20)"), ("chief_id", "INTEGER")],
    "exams": [("paper_number", "VARCHAR(40)"), ("chief_id", "INTEGER"), ("semester", "INTEGER"), ("start_date", "DATE"), ("end_date", "DATE"), ("usage", "JSON")],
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
        conn.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS ux_users_chief_code ON users (chief_code)"))


app = FastAPI(title="CoGrade", version="0.1.0", lifespan=lifespan)
for r in (auth.router, org.router, camp.router, ai_settings.router, exams.router, sheets.router):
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
