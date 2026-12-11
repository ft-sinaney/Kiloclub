"""Text helpers shared by the providers and the grading guardrails."""
from __future__ import annotations

import re

# [?word?] = the reader saw something but is not sure; [illegible] = unreadable.
UNCERTAIN_RE = re.compile(r"\[\?\s*(.*?)\s*\?\]", re.S)
ILLEGIBLE_RE = re.compile(r"\[\s*illegible[^\]]*\]", re.I)
# [diagram] or [diagram: what it shows] = the student drew something. It is never read as words and never marked by the AI.
DIAGRAM_RE = re.compile(r"\[\s*diagram\b[^\]]*\]", re.I)

_WORD_RE = re.compile(r"[a-z0-9]+(?:'[a-z]+)?")

STOPWORDS = frozenset(
    """a an the and or but if then else of to in on at by for from with without into over under about as is are was
    were be been being it its this that these those there their they them he she his her we our you your i me my
    do does did done can could should would may might will shall not no nor so such than too very also
    explain describe discuss define what why how which who whom when where write short note brief give list
    state mention differentiate between briefly detail elaborate include includes included example examples acts keeps used called known""".split()
)


def tokenize(text: str) -> list[str]:
    return _WORD_RE.findall(text.lower())


def stem(word: str) -> str:
    """Very light suffix stripper: enough to match 'processes' ~ 'process' without a heavy NLP dependency."""
    for suf in ("ization", "isation", "ations", "ation", "ingly", "ments", "ment", "ing", "ies", "ied", "ers", "es", "ed", "er", "ly", "s"):
        if len(word) > len(suf) + 3 and word.endswith(suf):
            word = word[: -len(suf)]
            if suf in ("ies", "ied"):
                word += "y"
            break
    return word


def content_stems(text: str) -> list[str]:
    return [stem(t) for t in tokenize(text) if t not in STOPWORDS and len(t) > 1]


def analyse_markers(text: str) -> dict:
    """Count readability markers in a transcript."""
    uncertain = [m.strip() for m in UNCERTAIN_RE.findall(text) if m.strip()]
    illegible = len(ILLEGIBLE_RE.findall(text))
    drawings = len(DIAGRAM_RE.findall(text))
    clean = strip_markers(text)
    tokens = len(tokenize(clean)) + illegible
    return {
        "uncertain_words": uncertain,
        "uncertain_count": len(uncertain),
        "illegible_count": illegible,
        "diagram_count": drawings,
        "token_count": max(tokens, 1),
    }


def strip_markers(text: str) -> str:
    text = DIAGRAM_RE.sub(" ", text)
    text = ILLEGIBLE_RE.sub(" ", text)
    text = UNCERTAIN_RE.sub(lambda m: m.group(1), text)
    return re.sub(r"[ \t]+", " ", text).strip()


def has_drawing(text: str) -> bool:
    return bool(DIAGRAM_RE.search(text))


def hide_drawing_notes(text: str) -> str:
    """What the grader sees: a bare [drawing] where the student drew something. The reader's own description of the
    drawing (which may be wrong) is dropped, so it can never earn marks."""
    return DIAGRAM_RE.sub("[drawing]", text)


def split_sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?])\s+|\n+", text)
    return [p.strip() for p in parts if p and p.strip()]


def round_half(x: float) -> float:
    """Round to the nearest 0.5 mark."""
    return round(x * 2) / 2


def split_marks(total: float, parts: int) -> list[float]:
    """Split `total` into `parts` shares in 0.5 steps that sum exactly to `total`."""
    if parts <= 0:
        return []
    units = int(round(total * 2))  # half-mark units
    base, extra = divmod(units, parts)
    shares = [base + (1 if i < extra else 0) for i in range(parts)]
    return [s / 2 for s in shares]


# ---- splitting a typed transcript into per-question answers --------------------------------

_PREFIX = r"(?:q(?:uestion)?\.?\s*|ans(?:wer)?\.?\s*(?:to\s*)?(?:q(?:uestion)?\.?\s*)?)"


def _heading_re(number: str, strict: bool) -> re.Pattern:
    n = re.escape(number)
    if strict:  # 'Q2', 'Q.2)', 'Ans 2:' ; the prefix is mandatory
        return re.compile(rf"^\s*{_PREFIX}\(?{n}\)?(?![A-Za-z0-9])\s*[\.\):\-]?\s*", re.I)
    # bare '2.', '2)', '(2)', '2:' ; a separator is mandatory, or the number alone on its line
    return re.compile(rf"^\s*(?:\(?{n}\)?\s*[\.\):\-]\s+|\(?{n}\)?\s*$)", re.I)


def _find_headings(lines: list[str], numbers: list[str], loose_ok: set[str]) -> list[tuple[int, str, int]]:
    found, cursor = [], 0
    for i, line in enumerate(lines):
        for j in range(cursor, len(numbers)):  # headings must appear in paper order
            n = numbers[j]
            m = _heading_re(n, True).match(line) or (_heading_re(n, False).match(line) if n in loose_ok else None)
            if m:
                found.append((i, n, m.end()))
                cursor = j + 1
                break
    return found


def split_answer_spans(lines: list[str], numbers: list[str]) -> list[tuple[str, int, int, int]]:
    """Where each answer sits in a list of text lines: (question number, first line, end line, column where the
    first line's answer text starts). Explicit headings ('Q2', 'Ans 2:') always count; a bare '2.' counts only for a
    question with no explicit heading anywhere, so a numbered list inside an answer is not mistaken for the next question."""
    explicit = {n for _, n, _ in _find_headings(lines, numbers, set())}
    marks = _find_headings(lines, numbers, set(numbers) - explicit)
    return [(num, i, marks[k + 1][0] if k + 1 < len(marks) else len(lines), col) for k, (i, num, col) in enumerate(marks)]


def split_answers_by_question(text: str, numbers: list[str]) -> dict[str, str]:
    """Split a typed answer sheet into per-question answers."""
    lines = text.splitlines()
    out: dict[str, str] = {n: "" for n in numbers}
    for num, start, end, col in split_answer_spans(lines, numbers):
        out[num] = "\n".join([lines[start][col:], *lines[start + 1:end]]).strip()
    return out
