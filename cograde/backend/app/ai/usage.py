"""Token and cost accounting for one unit of work (evaluating a sheet, re-marking a question).

Providers call record() after every request; callers wrap the work in track(). A context variable is
used so concurrent background evaluations never mix their counts.
"""
from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass

from .. import config


@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0
    calls: int = 0


_current: ContextVar[Usage | None] = ContextVar("cograde_usage", default=None)


def record(input_tokens: int | None, output_tokens: int | None) -> None:
    u = _current.get()
    if u is not None:
        u.input_tokens += int(input_tokens or 0)
        u.output_tokens += int(output_tokens or 0)
        u.calls += 1


@contextmanager
def track():
    u = Usage()
    token = _current.set(u)
    try:
        yield u
    finally:
        _current.reset(token)


def merge(existing: dict | None, u: Usage, model: str, price: tuple[float, float] | None = None) -> dict | None:
    """Add `u` to a stored usage dict. Cost is priced at the time of the work and then fixed."""
    if u.calls == 0:
        return existing
    prev = existing or {}
    price = price or config.price_for(model)
    cost = None if price is None else (u.input_tokens * price[0] + u.output_tokens * price[1]) / 1_000_000
    prev_cost = prev.get("cost_usd")
    total_cost = None if (cost is None and prev_cost is None) else (cost or 0) + (prev_cost or 0)
    return {
        "input_tokens": prev.get("input_tokens", 0) + u.input_tokens,
        "output_tokens": prev.get("output_tokens", 0) + u.output_tokens,
        "calls": prev.get("calls", 0) + u.calls,
        "cost_usd": None if total_cost is None else round(total_cost, 6),
        "model": model,
    }
