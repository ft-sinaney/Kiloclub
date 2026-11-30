"""File storage under UPLOAD_DIR. Only server-generated names are ever used on disk."""
from __future__ import annotations

from pathlib import Path

from . import config


def exam_dir(exam_id: int) -> Path:
    d = config.UPLOAD_DIR / f"exam_{int(exam_id)}"
    d.mkdir(parents=True, exist_ok=True)
    return d


def sheet_dir(exam_id: int, sheet_id: int) -> Path:
    d = exam_dir(exam_id) / f"sheet_{int(sheet_id)}"
    d.mkdir(parents=True, exist_ok=True)
    return d


def write_file(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def read_file(path: Path) -> bytes:
    return path.read_bytes()
