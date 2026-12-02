"""Reading accuracy: word error rate and character error rate against a human-typed copy."""
from __future__ import annotations

from .textutil import strip_markers, tokenize


def edit_distance(a: list, b: list) -> int:
    """Smallest number of insertions, deletions and substitutions that turns a into b."""
    prev = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        cur = [i]
        for j, y in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (x != y)))
        prev = cur
    return prev[-1]


def _words(text: str) -> list[str]:
    return tokenize(strip_markers(text))


def wer(reference: str, hypothesis: str) -> float:
    """Word error rate: 0 is perfect, 1 means as many errors as there are words. Case and punctuation are ignored."""
    ref, hyp = _words(reference), _words(hypothesis)
    if not ref:
        return 0.0 if not hyp else 1.0
    return edit_distance(ref, hyp) / len(ref)


def cer(reference: str, hypothesis: str) -> float:
    """Character error rate over the letters and digits only."""
    ref, hyp = list("".join(_words(reference))), list("".join(_words(hypothesis)))
    if not ref:
        return 0.0 if not hyp else 1.0
    return edit_distance(ref, hyp) / len(ref)
