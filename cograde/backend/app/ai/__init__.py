"""Engine selection.

COGRADE_AI=auto uses the first configured of: Claude (ANTHROPIC_API_KEY), Gemini (GEMINI_API_KEY),
any OpenAI-compatible endpoint (COGRADE_OPENAI_BASE_URL), and otherwise the offline baseline.
"""
from __future__ import annotations

import os

from .. import config
from .types import Provider, ProviderError

_cached: Provider | None = None


def has_claude_credentials() -> bool:
    return bool(os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"))


def _gemini_key() -> str:
    return os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or ""


def _build() -> Provider:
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
    global _cached
    if _cached is None:
        _cached = _build()
    return _cached


def set_provider(provider: Provider | None) -> None:
    """Swap the engine (used by tests)."""
    global _cached
    _cached = provider
