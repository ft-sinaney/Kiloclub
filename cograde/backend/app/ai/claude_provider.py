"""Claude engine (Anthropic API). Defaults to the cheapest current model, Claude Haiku 5.5.

Uses schema-constrained JSON output (output_config.format). A refusal or truncated response raises
ProviderError; the caller then flags the question for the teacher instead of guessing.
"""
from __future__ import annotations

import base64
import json
import re
from typing import Any

import anthropic

from .. import config
from . import usage
from .llm import LLMProvider
from .types import ProviderError


# Models that accept the `effort` setting. Older ones reject it, so it is simply left out for them.
_EFFORT_MODELS = re.compile(r"(haiku-5|sonnet-5|opus-5|opus-4-[678]|sonnet-4-6|fable|mythos)")


class ClaudeProvider(LLMProvider):
    def __init__(self, client: Any | None = None, model: str | None = None, api_key: str | None = None,
                 price: tuple[float, float] | None = None):
        self.client = client or (anthropic.Anthropic(api_key=api_key) if api_key else anthropic.Anthropic())
        self.price = price
        self.model = model or config.MODEL or config.DEFAULT_CLAUDE_MODEL
        self.name = f"claude ({self.model})"

    @staticmethod
    def _blocks(parts: list[dict]) -> list[dict]:
        out = []
        for p in parts:
            if p["type"] == "text":
                out.append(p)
            else:
                out.append({"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                                         "data": base64.standard_b64encode(p["jpeg"]).decode()}})
        return out

    def _complete(self, system: str, parts: list[dict], schema: dict, max_tokens: int) -> str:
        output_config: dict = {"format": {"type": "json_schema", "schema": schema}}
        if config.CLAUDE_EFFORT and _EFFORT_MODELS.search(self.model):
            output_config["effort"] = config.CLAUDE_EFFORT
        messages = [{"role": "user", "content": self._blocks(parts)}]
        try:
            try:
                resp = self.client.messages.create(model=self.model, max_tokens=max_tokens, system=system,
                                                   messages=messages, output_config=output_config)
            except anthropic.BadRequestError:
                # An older model may not support structured output: ask for JSON in the prompt instead.
                resp = self.client.messages.create(
                    model=self.model, max_tokens=max_tokens, messages=messages,
                    system=system + "\n\nReply with ONLY a JSON object that follows this JSON Schema:\n" + json.dumps(schema))
        except anthropic.AuthenticationError as exc:
            raise ProviderError("The AI service rejected the API key. Check it in the AI engine settings.") from exc
        except anthropic.RateLimitError as exc:
            raise ProviderError("The AI service is rate-limited right now. Try again in a minute.") from exc
        except anthropic.APIConnectionError as exc:
            raise ProviderError("Could not reach the AI service. Check the internet connection.") from exc
        except anthropic.APIStatusError as exc:
            raise ProviderError(f"The AI service returned an error ({exc.status_code}).") from exc
        u = getattr(resp, "usage", None)
        usage.record(getattr(u, "input_tokens", 0), getattr(u, "output_tokens", 0))
        if resp.stop_reason == "refusal":
            raise ProviderError("The AI declined to process this content.")
        if resp.stop_reason == "max_tokens":
            raise ProviderError("The AI response was cut off. Try splitting the upload into smaller parts.")
        return "".join(b.text for b in resp.content if getattr(b, "type", "") == "text")
