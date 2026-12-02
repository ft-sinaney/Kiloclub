"""AI engine settings.

A teacher can save their own API key (Claude, Gemini or ChatGPT). The admin can save a camp default used by anyone
without a key of their own, and is the only one who may point at a custom OpenAI-compatible server (for example a
local model), because a server address chosen by a teacher could be used to make this server call internal systems.

Keys are stored encrypted and are never returned: the API only ever shows the last four characters. Nobody can read
anyone else's key, the admin included.
"""
from __future__ import annotations

import re
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import ai, config, vault
from ..ai import readers
from ..access import require_role
from ..db import get_db
from ..models import ROLE_ADMIN, ROLE_TEACHER, AiSetting, User
from ..routers.exams import audit
from ..security import current_user

router = APIRouter(prefix="/api/ai", tags=["ai"])

_KEY_OK = re.compile(r"^[\x21-\x7e]{8,400}$")   # printable ASCII, no spaces or line breaks (blocks header injection)


def _view(row: AiSetting | None, full: bool = True) -> dict | None:
    if row is None:
        return None
    out = {"provider": row.provider, "model": row.model}
    if full:
        out.update({"key_hint": row.key_hint, "has_key": bool(row.api_key_enc), "base_url": row.base_url,
                    "price_in": row.price_in, "price_out": row.price_out, "updated_at": row.updated_at})
    return out


def _effective(db: Session, user: User) -> dict:
    try:
        provider, source = ai.resolve(db, user)
        choice = readers.current_choice(db)
        return {"engine": provider.name, "source": source, "error": None,
                "reads_handwriting": provider.can_read_handwriting or choice != "ai", "reader": choice}
    except ai.ProviderError as exc:
        return {"engine": None, "source": None, "reads_handwriting": False, "error": str(exc)}


def _mine(db: Session, user: User) -> AiSetting | None:
    return db.scalar(select(AiSetting).where(AiSetting.scope == "user", AiSetting.user_id == user.id))


def _camp(db: Session) -> AiSetting | None:
    return db.scalar(select(AiSetting).where(AiSetting.scope == "camp"))


@router.get("/settings")
def get_settings(user: User = Depends(current_user), db: Session = Depends(get_db)):
    camp = _camp(db)
    return {"mine": _view(_mine(db, user)) if user.role == ROLE_TEACHER else None,
            "camp": _view(camp, full=user.role == ROLE_ADMIN),
            "effective": _effective(db, user),
            "reader": {"current": readers.current_choice(db), "options": readers.options()}}


class SettingIn(BaseModel):
    provider: str
    model: str = Field(default="", max_length=120)
    api_key: str | None = None
    base_url: str = Field(default="", max_length=300)
    price_in: float | None = Field(default=None, ge=0, le=100000)
    price_out: float | None = Field(default=None, ge=0, le=100000)


def _clean_key(key: str | None) -> str | None:
    if key is None or not key.strip():
        return None
    key = key.strip()
    if not _KEY_OK.match(key):
        raise HTTPException(422, "That does not look like an API key. Paste it exactly as the provider shows it, without spaces or line breaks.")
    return key


def _clean_url(url: str) -> str:
    p = urlparse(url.strip())
    if p.scheme not in ("http", "https") or not p.netloc:
        raise HTTPException(422, "The server address must start with http:// or https://")
    return url.strip().rstrip("/")


def _save(db: Session, actor: User, row: AiSetting | None, scope: str, body: SettingIn, allowed: tuple[str, ...]) -> AiSetting:
    if body.provider not in allowed:
        raise HTTPException(422, f"Choose one of: {', '.join(allowed)}")
    model = body.model.strip()
    if body.provider != "claude" and not model:
        raise HTTPException(422, "Choose a model. Use 'Check key and load models' to see what your key can use.")
    if (body.price_in is None) != (body.price_out is None):
        raise HTTPException(422, "Enter both prices (input and output) or neither.")
    key = _clean_key(body.api_key)
    same_provider = row is not None and row.provider == body.provider
    if key is None and not (same_provider and row.api_key_enc) and body.provider != "custom":
        raise HTTPException(422, "Enter your API key.")
    base = _clean_url(body.base_url) if body.provider == "custom" else ""
    if body.provider == "custom" and not base:
        raise HTTPException(422, "Enter the server address.")
    if row is None:
        row = AiSetting(scope=scope, user_id=actor.id if scope == "user" else None)
        db.add(row)
    row.provider, row.model, row.base_url = body.provider, model, base
    if key is not None:
        row.api_key_enc, row.key_hint = vault.encrypt(key), vault.hint(key)
    elif not same_provider:
        row.api_key_enc, row.key_hint = "", ""     # a custom server may need no key
    row.price_in, row.price_out, row.updated_by = body.price_in, body.price_out, actor.id
    audit(db, actor, "ai.save", f"ai:{scope}", provider=body.provider, model=model)   # never the key
    db.commit()
    return row


@router.put("/settings/me")
def save_mine(body: SettingIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    require_role(user, ROLE_TEACHER)
    _save(db, user, _mine(db, user), "user", body, ai.PROVIDERS)
    return get_settings(user, db)


@router.delete("/settings/me")
def delete_mine(user: User = Depends(current_user), db: Session = Depends(get_db)):
    require_role(user, ROLE_TEACHER)
    row = _mine(db, user)
    if row is not None:
        audit(db, user, "ai.remove", "ai:user", provider=row.provider)
        db.delete(row)
        db.commit()
    return get_settings(user, db)


@router.put("/settings/camp")
def save_camp(body: SettingIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    require_role(user, ROLE_ADMIN)
    _save(db, user, _camp(db), "camp", body, ai.CAMP_PROVIDERS)
    return get_settings(user, db)


@router.delete("/settings/camp")
def delete_camp(user: User = Depends(current_user), db: Session = Depends(get_db)):
    require_role(user, ROLE_ADMIN)
    row = _camp(db)
    if row is not None:
        audit(db, user, "ai.remove", "ai:camp", provider=row.provider)
        db.delete(row)
        db.commit()
    return get_settings(user, db)


class CheckIn(BaseModel):
    scope: str = "me"            # me | camp
    provider: str
    api_key: str | None = None   # empty: check the key already saved for this scope
    base_url: str = ""


@router.post("/check")
def check_key(body: CheckIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Ask the provider which models this key can use. A key that works is shown to work; one that does not says why."""
    if body.scope == "camp":
        require_role(user, ROLE_ADMIN)
        row, allowed = _camp(db), ai.CAMP_PROVIDERS
    else:
        require_role(user, ROLE_TEACHER)
        row, allowed = _mine(db, user), ai.PROVIDERS
    if body.provider not in allowed:
        raise HTTPException(422, f"Choose one of: {', '.join(allowed)}")
    key = _clean_key(body.api_key)
    if key is None and row is not None and row.provider == body.provider and row.api_key_enc:
        key = vault.decrypt(row.api_key_enc)
    if key is None and body.provider != "custom":
        raise HTTPException(422, "Enter your API key first.")
    base = _clean_url(body.base_url or (row.base_url if row else "")) if body.provider == "custom" else ""
    try:
        models = ai.list_models(body.provider, key or "", base)
    except ai.ProviderError as exc:
        raise HTTPException(422, str(exc))
    return {"ok": True, "models": models}


class ReaderIn(BaseModel):
    reader: str


@router.put("/reader")
def set_reader(body: ReaderIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The admin chooses how handwriting is read: by the AI model, or by a free reader on this server."""
    require_role(user, ROLE_ADMIN)
    choice = body.reader.strip().lower()
    known = {o["id"]: o for o in readers.options()}
    if choice not in known:
        raise HTTPException(422, f"Choose one of: {', '.join(known)}")
    if not known[choice]["available"]:
        raise HTTPException(422, f"'{choice}' is not installed on this server. {known[choice]['hint']}")
    readers.set_choice(db, choice, user)
    audit(db, user, "reader.set", "ai:reader", reader=choice)
    db.commit()
    return get_settings(user, db)
