from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from sqlalchemy import inspect, text

from . import config
from .db import Base, engine
from .routers import auth, exams, org, sheets


@asynccontextmanager
async def lifespan(_app: FastAPI):
    Base.metadata.create_all(engine)
    _add_missing_columns()
    yield


def _add_missing_columns() -> None:
    """Tiny forward-only migration so databases created by an earlier version keep working."""
    cols = {c["name"] for c in inspect(engine).get_columns("answer_sheets")}
    if "usage" not in cols:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE answer_sheets ADD COLUMN usage JSON"))


app = FastAPI(title="CoGrade", version="0.1.0", lifespan=lifespan)
for r in (auth.router, org.router, exams.router, sheets.router):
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
