"""Facts read from the real project at build time (so numbers in the document cannot drift)."""
from __future__ import annotations

import ast
import os
import re
import subprocess
import sys
import tempfile
from collections import defaultdict
from pathlib import Path

from .helpers import APP, FRONT, ROOT

os.environ.setdefault("COGRADE_DATA_DIR", tempfile.mkdtemp(prefix="cograde-doc-"))
sys.path.insert(0, str(ROOT / "backend"))


def git(*args: str) -> str:
    return subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True).stdout.strip()


def loc(p: Path) -> int:
    return len(p.read_text().splitlines())


def backend_loc() -> dict[str, int]:
    out = {}
    for p in sorted(APP.rglob("*.py")):
        if "__pycache__" in p.parts:
            continue
        out[p.relative_to(APP.parent).as_posix()] = loc(p)
    return out


def test_loc() -> int:
    return sum(loc(p) for p in (ROOT / "backend" / "tests").glob("*.py"))


def frontend_loc() -> dict[str, int]:
    return {p.relative_to(FRONT.parent).as_posix(): loc(p) for p in sorted(FRONT.rglob("*.ts*"))}


def endpoints() -> list[dict]:
    from app.main import app

    spec = app.openapi()
    rows = []
    for path, ops in spec["paths"].items():
        for method, op in ops.items():
            if method.upper() not in {"GET", "POST", "PUT", "PATCH", "DELETE"}:
                continue
            rows.append({"method": method.upper(), "path": path, "summary": (op.get("summary") or "").strip(),
                         "tag": (op.get("tags") or [""])[0], "fn": op.get("operationId", "")})
    return rows


def tables() -> list[dict]:
    from app.db import Base
    import app.models  # noqa: F401

    out = []
    for name, t in sorted(Base.metadata.tables.items()):
        out.append({"name": name, "cols": [c.name for c in t.columns], "n": len(t.columns)})
    return out


def env_vars() -> list[tuple[str, str, str]]:
    """(name, default, where) for every COGRADE_* / provider variable read in the app."""
    pat = re.compile(r'os\.environ\.get\(\s*"([A-Z_]+)"(?:\s*,\s*([^)]*))?\)')
    found: dict[str, tuple[str, str]] = {}
    for p in sorted(APP.rglob("*.py")):
        text = p.read_text()
        for m in pat.finditer(text):
            name, default = m.group(1), (m.group(2) or "").strip()
            found.setdefault(name, (default, p.relative_to(APP.parent).as_posix()))
    for p in sorted(APP.rglob("*.py")):
        for m in re.finditer(r'os\.environ\[\s*"([A-Z_]+)"\s*\]', p.read_text()):
            found.setdefault(m.group(1), ("", p.relative_to(APP.parent).as_posix()))
    return [(k, v[0], v[1]) for k, v in sorted(found.items())]


def test_names() -> dict[str, list[str]]:
    out = {}
    for p in sorted((ROOT / "backend" / "tests").glob("test_*.py")):
        tree = ast.parse(p.read_text())
        out[p.name] = [n.name for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name.startswith("test_")]
    return out


def commits() -> list[tuple[str, str, str]]:
    raw = git("log", "--format=%h|%ad|%s", "--date=short", "--reverse")
    rows = []
    for l in raw.splitlines():
        h, d, s = l.split("|", 2)
        rows.append((h, d, s))
    return rows


def role_matrix_source() -> str:
    return (APP / "access.py").read_text()
