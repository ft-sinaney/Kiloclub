"""Build CoGrade-Technical-Documentation.pdf.

    cd cograde/docs && ../backend/.venv/bin/python -m build.build

Needs: the backend virtualenv (with pygments and pymupdf added), Node with Playwright (Chromium).
Pass 1 prints the PDF to learn which page each heading lands on; pass 2 prints again with the page numbers in the contents list.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

DOCS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(DOCS))

from build import ch_a, ch_b, ch_c, helpers  # noqa: E402
from build.helpers import esc, pygments_css  # noqa: E402

OUT_PDF = DOCS / "CoGrade-Technical-Documentation.pdf"
HTML = DOCS / "build" / "_document.html"
NODE = ["node", str(DOCS / "build" / "print_pdf.cjs")]


def toc_html(pages: dict[str, int] | None) -> str:
    rows = []
    for e in helpers.TOC:
        p = (pages or {}).get(e["id"], "")
        cls = "ch" if e["level"] == 1 else "sec"
        label = e["num"] if e["level"] == 2 else (e["num"] if e["num"].startswith("Appendix") else e["num"])
        rows.append(f'<li class="{cls}"><a href="#{e["id"]}"><span class="t">{esc(label)}&nbsp;&nbsp;{esc(e["title"])}</span><span class="dots"></span><span class="p">{p or "00"}</span></a></li>')
    return f'<section class="toc"><h1 style="break-before:page">Contents</h1><ol>{"".join(rows)}</ol></section>'


def compose() -> tuple[str, str]:
    """-> (cover+body html in order, chapters html). TOC is inserted separately because it needs the heading list."""
    helpers.TOC.clear()
    for k in helpers._n:
        helpers._n[k] = 0
    body = [
        ch_a.ch_overview(), ch_a.ch_setup(), ch_a.ch_architecture(), ch_a.ch_access(), ch_a.ch_data(), ch_a.ch_workflow(),
        ch_b.ch_algorithms(),
        ch_c.ch_ai_layer(), ch_c.ch_security(), ch_c.ch_measure(), ch_c.ch_api(), ch_c.ch_frontend(), ch_c.ch_testing(),
        ch_c.ch_status(), ch_c.ch_decisions(), ch_c.ch_limits(), ch_c.appendices(),
    ]
    return ch_a.cover(), "".join(body)


def write_html(cover: str, body: str, pages: dict[str, int] | None) -> None:
    css = (DOCS / "build" / "style.css").read_text() + pygments_css()
    html = (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><title>CoGrade: Technical documentation</title>'
            f'<style>{css}</style></head><body>{cover}{toc_html(pages)}{body}</body></html>')
    HTML.write_text(html)


def print_pdf() -> list[list]:
    r = subprocess.run([*NODE, str(HTML), str(OUT_PDF)], capture_output=True, text=True)
    if r.returncode != 0:
        raise SystemExit(f"print failed:\n{r.stdout}\n{r.stderr}")
    import pymupdf

    with pymupdf.open(OUT_PDF) as d:
        return d.get_toc()


def norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", s.lower())


def page_map(outline: list[list]) -> dict[str, int]:
    want = {norm(("" if e["num"].startswith("Appendix") else e["num"]) + e["title"]): e for e in helpers.TOC}
    want2 = {norm(e["num"] + e["title"]): e for e in helpers.TOC}   # appendix headings repeat their label
    found: dict[str, int] = {}
    for level, title, page in outline:
        key = norm(title)
        e = want.get(key) or want2.get(key)
        if e and e["id"] not in found:
            found[e["id"]] = page
    return found


def main() -> None:
    cover, body = compose()
    write_html(cover, body, None)
    pages = page_map(print_pdf())
    missing = [e["title"] for e in helpers.TOC if e["id"] not in pages]
    if missing:
        print("warning: headings not found in outline:", missing[:8])
    write_html(cover, body, pages)
    outline = print_pdf()
    again = page_map(outline)
    if again != pages:   # the contents page numbers themselves never change the layout, but check
        print("page numbers moved between passes; running a third pass")
        write_html(cover, body, again)
        print_pdf()
    import pymupdf

    with pymupdf.open(OUT_PDF) as d:
        print(f"wrote {OUT_PDF} ({d.page_count} pages, {OUT_PDF.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()
