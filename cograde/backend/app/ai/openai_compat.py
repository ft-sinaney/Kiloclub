"""Engine for any OpenAI-compatible chat endpoint: Google Gemini, Ollama (local models), OpenRouter, Together...

    Gemini   COGRADE_AI=gemini  GEMINI_API_KEY=...  COGRADE_MODEL=<a Flash / Flash-Lite model id>
    Local    COGRADE_AI=openai  COGRADE_OPENAI_BASE_URL=http://localhost:11434/v1  COGRADE_MODEL=<a vision model>
    Other    COGRADE_AI=openai  COGRADE_OPENAI_BASE_URL=...  COGRADE_OPENAI_API_KEY=...  COGRADE_MODEL=...

Not every model supports schema-constrained output, so the schema is written into the prompt, JSON mode is
requested, and the reply is validated in code (see llm.py). Rate limits are common on free tiers, so 429 and
5xx responses are retried with backoff before giving up.
"""
from __future__ import annotations

import base64
import json
import time
from typing import Callable

import httpx

from . import usage
from .llm import LLMProvider
from .types import ProviderError


class OpenAICompatProvider(LLMProvider):
    def __init__(self, base_url: str, api_key: str, model: str, label: str = "openai-compatible",
                 client: httpx.Client | None = None, sleep: Callable[[float], None] = time.sleep, max_retries: int = 3,
                 price: tuple[float, float] | None = None):
        if not model:
            raise ProviderError(
                f"Set COGRADE_MODEL to the model id to use with {label} "
                "(model ids change, so copy one from the provider's model list)."
            )
        self.base_url, self.api_key, self.model = base_url.rstrip("/"), api_key, model
        self.client = client or httpx.Client(timeout=180)
        self._sleep, self._max_retries = sleep, max_retries
        self.price = price
        self.name = f"{label} ({model})"

    @staticmethod
    def _content(parts: list[dict]) -> list[dict]:
        out = []
        for p in parts:
            if p["type"] == "text":
                out.append(p)
            else:
                b64 = base64.standard_b64encode(p["jpeg"]).decode()
                out.append({"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}})
        return out

    def _post(self, body: dict) -> httpx.Response:
        headers = {"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}
        attempt = 0
        while True:
            try:
                r = self.client.post(f"{self.base_url}/chat/completions", json=body, headers=headers)
            except httpx.TransportError as exc:
                raise ProviderError("Could not reach the AI service. Check the internet connection or the endpoint address.") from exc
            if r.status_code == 400:
                # Models differ in what they accept. Drop or rename the parameter the endpoint objects to and retry.
                if "response_format" in body and "response_format" in r.text:
                    body.pop("response_format")  # no JSON mode here; the prompt still demands JSON
                    continue
                if "max_tokens" in body and "max_tokens" in r.text and "max_completion_tokens" in r.text:
                    body["max_completion_tokens"] = body.pop("max_tokens")  # newer OpenAI models
                    continue
                if "temperature" in body and "temperature" in r.text:
                    body.pop("temperature")  # some models only allow the default
                    continue
            if r.status_code in (429, 500, 502, 503, 504) and attempt < self._max_retries:
                try:
                    delay = float(r.headers.get("retry-after", ""))
                except ValueError:
                    delay = 2.0 * (2 ** attempt)
                self._sleep(min(delay, 30.0))
                attempt += 1
                continue
            return r

    def _complete(self, system: str, parts: list[dict], schema: dict, max_tokens: int) -> str:
        body = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system + "\n\nReply with ONLY a JSON object that follows this JSON Schema:\n" + json.dumps(schema)},
                {"role": "user", "content": self._content(parts)},
            ],
            "max_tokens": max_tokens,
            "temperature": 0,
            "response_format": {"type": "json_object"},
        }
        r = self._post(body)
        if r.status_code in (401, 403):
            raise ProviderError("The AI service rejected the API key.")
        if r.status_code == 404:
            raise ProviderError(f"The AI service does not know the model '{self.model}'. Check COGRADE_MODEL.")
        if r.status_code == 429:
            raise ProviderError("The AI service is rate-limited (free tiers allow only a few requests per minute). Try again shortly.")
        if r.status_code >= 400:
            raise ProviderError(f"The AI service returned an error ({r.status_code}).")
        try:
            data = r.json()
            choice = data["choices"][0]
            content = choice["message"]["content"]
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise ProviderError("The AI service sent a reply this system could not read.") from exc
        u = data.get("usage") or {}
        usage.record(u.get("prompt_tokens"), u.get("completion_tokens"))
        if choice.get("finish_reason") == "length":
            raise ProviderError("The AI response was cut off. Try splitting the upload into smaller parts.")
        if choice.get("finish_reason") == "content_filter":
            raise ProviderError("The AI declined to process this content.")
        if isinstance(content, list):
            content = "".join(c.get("text", "") for c in content if isinstance(c, dict))
        return content or ""
