"""Unique identifiers: staff IDs for people, paper numbers for question papers."""
from __future__ import annotations

import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import Exam, User

PREFIX = {"admin": "ADM", "chairman": "CHM", "teacher": "TCH"}
_VALID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9\-_/.]{1,19}$")


def _next(existing: list[str | None], prefix: str, width: int = 4) -> str:
    nums = [int(m.group(1)) for v in existing if v and (m := re.fullmatch(rf"{re.escape(prefix)}-(\d+)", v))]
    return f"{prefix}-{(max(nums) + 1 if nums else 1):0{width}d}"


def next_staff_id(db: Session, role: str) -> str:
    prefix = PREFIX[role]
    return _next(list(db.scalars(select(User.staff_id).where(User.staff_id.like(f"{prefix}-%"))).all()), prefix)


def next_paper_number(db: Session) -> str:
    return _next(list(db.scalars(select(Exam.paper_number).where(Exam.paper_number.like("QP-%"))).all()), "QP")


def clean_code(value: str, what: str) -> str:
    """Validate a hand-typed ID or number: 2-20 characters, letters/digits and - _ / . only."""
    v = (value or "").strip().upper()
    if not _VALID.match(v):
        raise ValueError(f"{what} must be 2-20 characters: letters, digits and - _ / . only")
    return v


def next_chief_code(db: Session) -> str:
    """CHIEF-001, CHIEF-002 ...: unique per chief, in the order the chairman allocates them."""
    return _next(list(db.scalars(select(User.chief_code).where(User.chief_code.like("CHIEF-%"))).all()), "CHIEF", width=3)
