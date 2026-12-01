"""Choosing the AI engine.

Whose key is used (first match wins):  the acting person's own key  ->  the camp default the admin set  ->
the server's environment configuration (ANTHROPIC_API_KEY, GEMINI_API_KEY, COGRADE_OPENAI_BASE_URL)  ->  the
offline baseline.  Valuation uses the examiner's key; the chief's key pays for the paper and rubric work.
"""
from __future__ import annotations

import os

import httpx

from .. import config, vault
from .types import Provider, ProviderError

OPENAI_BASE_URL = "https://api.openai.com/v1"
PROVIDERS = ("claude", "gemini", "openai")          # what a teacher may choose
CAMP_PROVIDERS = PROVIDERS + ("custom",)            # the admin may also point at any OpenAI-compatible server

_override: Provider | None = None        # set by tests
_env_cached: Provider | None = None
_built: dict[tuple, Provider] = {}       # providers built from saved settings, keyed by (id, last update)


def has_claude_credentials() -> bool:
    return bool(os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"))


def _gemini_key() -> str:
    return os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or ""


def http_client() -> httpx.Client:
    """One place to create HTTP clients, so tests can swap in a fake transport."""
    return httpx.Client(timeout=180)


def _build_env() -> Provider:
    mode = config.AI_MODE
    if mode == "auto":
        mode = ("claude" if has_claude_credentials() else "gemini" if _gemini_key()
                else "openai" if config.OPENAI_BASE_URL else "local")
    if mode == "claude":
        if not has_claude_credentials():
            raise ProviderError("COGRADE_AI=claude but ANTHROPIC_API_KEY is not set.")
        from .claude_provider import ClaudeProvider

        return ClaudeProvider()
    if mode == "gemini":
        if not _gemini_key():
            raise ProviderError("COGRADE_AI=gemini but GEMINI_API_KEY is not set.")
        from .openai_compat import OpenAICompatProvider

        return OpenAICompatProvider(config.GEMINI_BASE_URL, _gemini_key(), config.MODEL, label="gemini")
    if mode == "openai":
        if not config.OPENAI_BASE_URL:
            raise ProviderError("COGRADE_AI=openai but COGRADE_OPENAI_BASE_URL is not set.")
        from .openai_compat import OpenAICompatProvider

        return OpenAICompatProvider(config.OPENAI_BASE_URL, os.environ.get("COGRADE_OPENAI_API_KEY", ""), config.MODEL)
    if mode == "local":
        from .local_provider import LocalProvider

        return LocalProvider()
    raise ProviderError(f"Unknown COGRADE_AI value '{mode}'. Use auto, claude, gemini, openai or local.")


def get_provider() -> Provider:
    """The server-level engine (environment configuration, else the offline baseline)."""
    global _env_cached
    if _override is not None:
        return _override
    if _env_cached is None:
        _env_cached = _build_env()
    return _env_cached


def set_provider(provider: Provider | None) -> None:
    """Force one engine for everything (tests). None clears it and any cached engines."""
    global _override, _env_cached
    _override, _env_cached = provider, None
    _built.clear()


# ---- engines built from keys saved in the app --------------------------------------------------

def build_from_setting(row, key: str) -> Provider:
    price = (row.price_in, row.price_out) if row.price_in is not None and row.price_out is not None else None
    if row.provider == "claude":
        from .claude_provider import ClaudeProvider

        return ClaudeProvider(model=row.model or config.DEFAULT_CLAUDE_MODEL, api_key=key, price=price)
    from .openai_compat import OpenAICompatProvider

    base = {"gemini": config.GEMINI_BASE_URL, "openai": OPENAI_BASE_URL, "custom": row.base_url}.get(row.provider)
    if not base:
        raise ProviderError("This AI engine is not set up correctly. Open AI engine settings and save it again.")
    return OpenAICompatProvider(base, key, row.model, label={"openai": "chatgpt"}.get(row.provider, row.provider),
                                client=http_client(), price=price)


def _from_row(row) -> Provider | None:
    if row is None:
        return None
    key = vault.decrypt(row.api_key_enc) if row.api_key_enc else ""
    if key is None:
        raise ProviderError("The saved AI key can no longer be read. Open AI engine settings and enter it again.")
    ident = (row.id, row.updated_at.isoformat() if row.updated_at else "")
    if ident not in _built:
        if len(_built) > 64:
            _built.clear()
        _built[ident] = build_from_setting(row, key)
    return _built[ident]


def resolve(db, user) -> tuple[Provider, str]:
    """The engine for this person, and where it came from: 'your key', 'camp key', 'server' or 'offline'."""
    from sqlalchemy import select

    from ..models import AiSetting

    if _override is not None:
        return _override, "server"
    if user is not None and user.role == "teacher":
        mine = db.scalar(select(AiSetting).where(AiSetting.scope == "user", AiSetting.user_id == user.id))
        if mine is not None:
            return _from_row(mine), "your key"
    camp = db.scalar(select(AiSetting).where(AiSetting.scope == "camp"))
    if camp is not None:
        return _from_row(camp), "camp key"
    provider = get_provider()
    return provider, ("offline" if provider.name == "offline-baseline" else "server")


def resolve_provider(db, user) -> Provider:
    return resolve(db, user)[0]


# ---- listing a key's models (also proves the key works) ----------------------------------------

def list_models(provider: str, key: str, base_url: str = "") -> list[str]:
    if provider == "claude":
        import anthropic

        try:
            ids = [m.id for m in anthropic.Anthropic(api_key=key).models.list(limit=100)]
        except anthropic.AuthenticationError as exc:
            raise ProviderError("The AI service rejected this key.") from exc
        except anthropic.APIConnectionError as exc:
            raise ProviderError("Could not reach the AI service. Check the internet connection.") from exc
        except anthropic.APIStatusError as exc:
            raise ProviderError(f"The AI service returned an error ({exc.status_code}).") from exc
        return sorted(ids)
    base = {"gemini": config.GEMINI_BASE_URL, "openai": OPENAI_BASE_URL, "custom": base_url}.get(provider, "")
    if not base:
        raise ProviderError("Unknown AI provider.")
    headers = {"Authorization": f"Bearer {key}"} if key else {}
    try:
        r = http_client().get(base.rstrip("/") + "/models", headers=headers, timeout=30)
    except httpx.TransportError as exc:
        raise ProviderError("Could not reach the AI service. Check the internet connection.") from exc
    if r.status_code in (401, 403):
        raise ProviderError("The AI service rejected this key.")
    if r.status_code >= 400:
        raise ProviderError(f"The AI service returned an error ({r.status_code}).")
    try:
        data = r.json().get("data", [])
        return sorted({str(m["id"]).removeprefix("models/") for m in data if isinstance(m, dict) and "id" in m})
    except (ValueError, AttributeError, KeyError) as exc:
        raise ProviderError("The AI service sent a model list this system could not read.") from exc
