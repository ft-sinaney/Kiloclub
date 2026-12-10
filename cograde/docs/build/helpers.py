"""Helpers for building the CoGrade technical document.

Code listings are cut out of the real source files by name (via `ast`), so the PDF can never show code that
differs from the repository. Tables of endpoints, tables and settings are generated from the running app.
"""
from __future__ import annotations

import ast
import html
import re
from pathlib import Path

from pygments import highlight
from pygments.formatters import HtmlFormatter
from pygments.lexers import get_lexer_by_name

ROOT = Path(__file__).resolve().parents[2]          # .../cograde
APP = ROOT / "backend" / "app"
FRONT = ROOT / "frontend" / "src"

_fmt = HtmlFormatter(nowrap=True, classprefix="t-")


def esc(s: str) -> str:
    return html.escape(s, quote=False)


def pygments_css() -> str:
    # a quiet palette that stays readable when printed
    return """
.t-k,.t-kn,.t-kd,.t-kc,.t-kr,.t-ow{color:#7a3e9d;font-weight:600}
.t-nf,.t-nc,.t-fm{color:#0b5cad;font-weight:600}
.t-s,.t-s1,.t-s2,.t-sa,.t-sb,.t-sc,.t-sd,.t-se,.t-si,.t-sx{color:#1d7a46}
.t-sd{color:#6b7280;font-style:italic}
.t-c,.t-c1,.t-cm,.t-cp,.t-ch{color:#6b7280;font-style:italic}
.t-m,.t-mi,.t-mf,.t-mh,.t-il{color:#b4530a}
.t-nb,.t-bp{color:#0b6b6b}
.t-nd{color:#9a3412}
.t-o{color:#444}
"""


def _find(tree: ast.AST, path: list[str]):
    nodes = getattr(tree, "body", [])
    node = None
    for name in path:
        node = next((n for n in nodes if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and n.name == name), None)
        if node is None:
            raise KeyError(f"{name} not found (path {path})")
        nodes = getattr(node, "body", [])
    return node


def _span(src: str, symbol: str) -> tuple[int, int]:
    node = _find(ast.parse(src), symbol.split("."))
    first = min([node.lineno] + [d.lineno for d in node.decorator_list])
    return first, node.end_lineno


def _highlight(lines: list[str], lang: str) -> str:
    lex = get_lexer_by_name(lang)
    return highlight("\n".join(lines), lex, _fmt).rstrip("\n").split("\n")


def listing(path: str, symbols: list[str] | str | None = None, *, lines: tuple[int, int] | None = None,
            caption: str = "", lang: str | None = None, base: Path | None = None, trim_doc: bool = False) -> str:
    """A highlighted listing taken from a real file. `symbols` are function/class names ('Class.method' allowed)."""
    base = base or APP
    file = base / path
    src = file.read_text()
    all_lines = src.split("\n")
    lang = lang or {".py": "python", ".ts": "typescript", ".tsx": "tsx", ".css": "css", ".json": "json"}.get(file.suffix, "text")
    spans: list[tuple[int, int, str]] = []
    if lines:
        spans.append((lines[0], lines[1], f"lines {lines[0]}-{lines[1]}"))
    else:
        syms = [symbols] if isinstance(symbols, str) else (symbols or [])
        for s in syms:
            a, b = _span(src, s)
            spans.append((a, b, s))
    rel = file.relative_to(ROOT).as_posix()
    blocks = []
    for a, b, name in spans:
        chunk = all_lines[a - 1:b]
        hl = _highlight(chunk, lang)
        rows = "".join(f'<span class="ln" data-n="{a + i}">{l}</span>' for i, l in enumerate(hl))
        blocks.append(f'<div class="cap"><span class="cp">{esc(rel)}</span><span class="cs">{esc(name)}</span></div><pre>{rows}</pre>')
    cap = f'<div class="fcap">{caption}</div>' if caption else ""
    return f'<figure class="code">{"".join(blocks)}{cap}</figure>'


def snippet(text: str, lang: str = "bash", caption: str = "") -> str:
    """A highlighted block of literal text (commands, JSON examples)."""
    lines = text.rstrip("\n").split("\n")
    hl = _highlight(lines, lang) if lang != "text" else [esc(l) for l in lines]
    rows = "".join(f'<span class="l">{l}</span>' for l in hl)
    cap = f'<div class="fcap">{caption}</div>' if caption else ""
    return f'<figure class="code plain"><pre>{rows}</pre>{cap}</figure>'


def output(text: str, caption: str = "") -> str:
    """Real program output, shown in a plain box."""
    cap = f'<div class="fcap">{caption}</div>' if caption else ""
    return f'<figure class="code out"><div class="cap"><span class="cp">output</span></div><pre>{esc(text.rstrip())}</pre>{cap}</figure>'


def table(headers: list[str], rows: list[list[str]], cls: str = "", widths: list[str] | None = None) -> str:
    cols = ""
    if widths:
        cols = "<colgroup>" + "".join(f'<col style="width:{w}">' for w in widths) + "</colgroup>"
    head = "".join(f"<th>{h}</th>" for h in headers)
    body = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows)
    return f'<table class="{cls}">{cols}<thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>'


def callout(kind: str, title: str, body: str) -> str:
    return f'<div class="callout {kind}"><div class="ct">{title}</div>{body}</div>'


def c(s: str) -> str:
    """Inline code."""
    return f"<code>{esc(s)}</code>"


def loc(path: Path) -> int:
    return len(path.read_text().splitlines())


def slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


# ---- headings with automatic numbering and a table of contents ------------------------------------------------------

TOC: list[dict] = []
_n = {"h1": 0, "h2": 0, "appendix": 0}


def h1(title: str, lead: str = "", appendix: bool = False, newpage: bool = False) -> str:
    if appendix:
        _n["appendix"] += 1
        num = "ABCDEFG"[_n["appendix"] - 1]
        label = f"Appendix {num}"
    else:
        _n["h1"] += 1
        num = str(_n["h1"])
        label = num
    _n["h2"] = 0
    hid = f"c-{slug(title)}"
    TOC.append({"level": 1, "id": hid, "num": label, "title": title})
    lead_html = f'<p class="chapter-lead">{lead}</p>' if lead else ""
    cls = ' class="np"' if newpage else ""
    return f'<h1 id="{hid}"{cls}><span class="num">{label if appendix else num}</span>{esc(title)}</h1>{lead_html}'


def h2(title: str) -> str:
    _n["h2"] += 1
    ch = _n["h1"] if not _n["appendix"] else "ABCDEFG"[_n["appendix"] - 1]
    num = f"{ch}.{_n['h2']}"
    hid = f"s-{slug(title)}-{_n['h1']}-{_n['h2']}"
    TOC.append({"level": 2, "id": hid, "num": num, "title": title})
    return f'<h2 id="{hid}"><span class="num">{num}</span>{esc(title)}</h2>'
