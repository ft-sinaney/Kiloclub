"""Engine selection. Claude when an API key is available, otherwise the offline baseline."""
from __future__ import annotations

import os

from .. import config
from .types import Provider, ProviderError

_cached: Provider | None = None


def has_claude_credentials() -> bool:
    return bool(os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"))


def get_provider() -> Provider:
    global _cached
    if _cached is not None:
        return _cached
    mode = config.AI_MODE
    if mode == "claude" or (mode == "auto" and has_claude_credentials()):
        if not has_claude_credentials():
            raise ProviderError("COGRADE_AI=claude but ANTHROPIC_API_KEY is not set.")
        from .claude_provider import ClaudeProvider

        _cached = ClaudeProvider()
    else:
        from .local_provider import LocalProvider

        _cached = LocalProvider()
    return _cached


def set_provider(provider: Provider | None) -> None:
    """Swap the engine (used by tests)."""
    global _cached
    _cached = provider
