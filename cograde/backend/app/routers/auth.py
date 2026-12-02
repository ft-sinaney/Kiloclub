from __future__ import annotations

import time

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import ai, config
from ..ai import readers
from ..db import get_db
from ..models import User
from ..security import create_token, current_user, verify_password
from ..serializers import user_out

router = APIRouter(prefix="/api", tags=["auth"])

# Slow down password guessing: after MAX_FAILS wrong passwords for one account within WINDOW seconds, that account's
# sign-in is refused until the window passes. Kept in memory, so a restart clears it. (It can also lock a real user out
# for a few minutes if someone keeps guessing; that is the trade-off.)
MAX_FAILS, WINDOW = 5, 300
_fails: dict[str, list[float]] = {}


def _throttled(ident: str, now: float) -> bool:
    recent = [t for t in _fails.get(ident, []) if now - t < WINDOW]
    _fails[ident] = recent
    return len(recent) >= MAX_FAILS


def user_view(db: Session, u: User) -> dict:
    """The user plus their place in the camp (chief code, or the chief they work under)."""
    out = user_out(u)
    if u.camp_role == "additional" and u.chief_id:
        chief = db.get(User, u.chief_id)
        out["chief"] = {"id": chief.id, "name": chief.name, "chief_code": chief.chief_code} if chief else None
    return out


class LoginIn(BaseModel):
    email: str
    password: str


@router.post("/auth/login")
def login(body: LoginIn, db: Session = Depends(get_db)):
    ident = body.email.strip().lower()  # an email address or a staff ID
    now = time.time()
    if _throttled(ident, now):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many wrong passwords. Try again in a few minutes.")
    user = db.scalar(select(User).where((func.lower(User.email) == ident) | (func.lower(User.staff_id) == ident)))
    # same message for unknown user and wrong password
    if user is None or not user.active or not verify_password(body.password, user.password_hash):
        _fails.setdefault(ident, []).append(now)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Incorrect email or password")
    _fails.pop(ident, None)
    return {"token": create_token(user), "user": user_view(db, user)}


@router.get("/auth/me")
def me(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return user_view(db, user)


@router.get("/system")
def system_info(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Which AI engine this person's work will use, and whose key it is, so the UI can say so honestly."""
    try:
        provider, source = ai.resolve(db, user)
        choice = readers.current_choice(db)
        return {"engine": provider.name, "source": source, "error": None, "ocr_threshold": config.OCR_CONFIDENCE_THRESHOLD,
                "reader": choice, "reads_handwriting": provider.can_read_handwriting or choice != "ai"}
    except Exception as exc:
        return {"engine": None, "source": None, "reads_handwriting": False, "error": str(exc), "ocr_threshold": config.OCR_CONFIDENCE_THRESHOLD}
