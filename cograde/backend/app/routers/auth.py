from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import ai, config
from ..db import get_db
from ..models import Assignment, Subject, User
from ..security import create_token, current_user, verify_password
from ..serializers import user_out

router = APIRouter(prefix="/api", tags=["auth"])


def user_view(db: Session, u: User) -> dict:
    """The user plus their camp roles, so the UI can show 'Chief of Operating Systems' and the right menus."""
    rows = db.execute(select(Assignment, Subject).join(Subject, Subject.id == Assignment.subject_id)
                      .where(Assignment.user_id == u.id).order_by(Subject.name)).all()
    return {**user_out(u), "assignments": [{"subject_id": s.id, "subject": s.name, "camp_role": a.camp_role} for a, s in rows]}


class LoginIn(BaseModel):
    email: str
    password: str


@router.post("/auth/login")
def login(body: LoginIn, db: Session = Depends(get_db)):
    ident = body.email.strip().lower()  # an email address or a staff ID
    user = db.scalar(select(User).where((func.lower(User.email) == ident) | (func.lower(User.staff_id) == ident)))
    # same message for unknown user and wrong password
    if user is None or not user.active or not verify_password(body.password, user.password_hash):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Incorrect email or password")
    return {"token": create_token(user), "user": user_view(db, user)}


@router.get("/auth/me")
def me(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return user_view(db, user)


@router.get("/system")
def system_info(user: User = Depends(current_user)):
    """Which AI engine is active, so the UI can say so honestly."""
    try:
        provider = ai.get_provider()
        return {"engine": provider.name, "reads_handwriting": provider.can_read_handwriting, "error": None,
                "ocr_threshold": config.OCR_CONFIDENCE_THRESHOLD}
    except Exception as exc:
        return {"engine": None, "reads_handwriting": False, "error": str(exc), "ocr_threshold": config.OCR_CONFIDENCE_THRESHOLD}
