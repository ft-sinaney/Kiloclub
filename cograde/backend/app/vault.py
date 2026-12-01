"""Encryption for stored AI API keys (Fernet: AES-128-CBC with an HMAC). The key is derived from COGRADE_SECRET_KEY."""
from __future__ import annotations

import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken

from . import config


def _fernet() -> Fernet:
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(config.SECRET_KEY.encode()).digest()))


def encrypt(plain: str) -> str:
    return _fernet().encrypt(plain.encode()).decode()


def decrypt(token: str) -> str | None:
    """The plain key, or None if it cannot be read (the secret changed, or the data is damaged)."""
    try:
        return _fernet().decrypt(token.encode()).decode()
    except (InvalidToken, ValueError):
        return None


def hint(key: str) -> str:
    """What the UI may show of a saved key: its last four characters."""
    return "…" + key[-4:] if len(key) >= 8 else "…"
