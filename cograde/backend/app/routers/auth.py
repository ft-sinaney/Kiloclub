from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import ai, config
from ..db import get_db
from ..models import User
from ..security import create_token, current_user, verify_password
from ..serializers import user_out

router = APIRouter(prefix="/api", tags=["auth"])


class LoginIn(BaseModel):
    email: str
    password: str


@router.post("/auth/login")
def login(body: LoginIn, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == body.email.strip().lower()))
    # same message for unknown user and wrong password
    if user is None or not user.active or not verify_password(body.password, user.password_hash):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Incorrect email or password")
    return {"token": create_token(user), "user": user_out(user)}


@router.get("/auth/me")
def me(user: User = Depends(current_user)):
    return user_out(user)


@router.get("/system")
def system_info(user: User = Depends(current_user)):
    """Which AI engine is active, so the UI can say so honestly."""
    try:
        provider = ai.get_provider()
        return {"engine": provider.name, "reads_handwriting": provider.can_read_handwriting, "error": None,
                "ocr_threshold": config.OCR_CONFIDENCE_THRESHOLD}
    except Exception as exc:
        return {"engine": None, "reads_handwriting": False, "error": str(exc), "ocr_threshold": config.OCR_CONFIDENCE_THRESHOLD}
