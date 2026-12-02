"""Compare handwriting readers on YOUR pages, so the choice is made on evidence.

    python -m app.bench --pages ./my-pages --readers tesseract,trocr,ai --out report.md
    python -m app.bench --demo            # quick check on generated printed pages, to see the tool work

Put each page in the folder as an image or PDF with a typed copy of what is written beside it:
    page1.jpg + page1.txt,  page2.png + page2.txt ...
The .txt must be the true text, typed by a person, in reading order. Readers:
    tesseract   free, runs here          trocr   free handwriting model (needs torch + transformers)
    ai          the vision AI model set by ANTHROPIC_API_KEY / GEMINI_API_KEY (+ COGRADE_MODEL), costs a little

Reports word error rate (WER) and character error rate (CER): 0% is perfect, 100% means as many errors as there are
words. Lower is better. Pages with a real mix of tidy and messy writers will tell you far more than a few examples.
"""
from __future__ import annotations

import argparse
import sys
import tempfile
import time
from pathlib import Path

import cv2
import numpy as np

from . import ai, config
from .ai import readers, usage
from .ai.documents import load_upload, preprocess_page
from .ai.metrics import cer, wer
from .ai.types import ProviderError

IMAGE_TYPES = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff", ".pdf"}
DEMO_TEXT = ["An operating system manages hardware and software resources.",
             "A process is a program in execution with its own registers and stack.",
             "Deadlock needs mutual exclusion hold and wait no preemption and circular wait."]


def find_pairs(folder: Path) -> list[tuple[Path, str]]:
    pairs = []
    for f in sorted(folder.iterdir()):
        truth = f.with_suffix(".txt")
        if f.suffix.lower() in IMAGE_TYPES and truth.exists():
            pairs.append((f, truth.read_text(encoding="utf-8", errors="replace")))
    return pairs


def make_demo(folder: Path) -> None:
    for i, text in enumerate(DEMO_TEXT, 1):
        img = np.full((140, 1500, 3), 255, np.uint8)
        cv2.putText(img, text, (30, 85), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (25, 25, 25), 2, cv2.LINE_AA)
        cv2.imwrite(str(folder / f"demo{i}.png"), img)
        (folder / f"demo{i}.txt").write_text(text, encoding="utf-8")


def build_reader(name: str) -> readers.Reader:
    if name == "ai":
        return readers.AiReader(ai.get_provider())
    if name not in readers.REGISTRY:
        raise ProviderError(f"Unknown reader '{name}'. Choose from: ai, {', '.join(readers.REGISTRY)}.")
    r = readers.REGISTRY[name]()
    ok, hint = r.available()
    if not ok:
        raise ProviderError(f"'{name}' is not usable here. {hint}")
    return r


def run_reader(reader: readers.Reader, pairs: list[tuple[Path, str]], preprocess: bool) -> dict:
    rows, secs = [], 0.0
    words = unsure = 0
    with usage.track() as used:
        for path, truth in pairs:
            pages = load_upload(path.name, path.read_bytes()).pages
            if preprocess:
                pages = [preprocess_page(p)[0] for p in pages]
            t0 = time.perf_counter()
            lines = [l for p in pages for l in reader.read_page(p)]
            secs += time.perf_counter() - t0
            hyp = "\n".join(l.text for l in lines)
            for l in lines:
                rendered = readers.render_line(l)
                words += max(len(l.text.split()), 1)
                unsure += rendered.count("[?") + rendered.count("[illegible]")
            rows.append((path.name, wer(truth, hyp), cer(truth, hyp)))
    price = getattr(getattr(reader, "provider", None), "price", None) or config.price_for(getattr(getattr(reader, "provider", None), "model", ""))
    cost = None
    if used.calls:
        cost = (used.input_tokens * price[0] + used.output_tokens * price[1]) / 1e6 if price else None
    return {"name": reader.name, "rows": rows, "wer": float(np.mean([r[1] for r in rows])), "cer": float(np.mean([r[2] for r in rows])),
            "sec_per_page": secs / max(len(rows), 1), "unsure": unsure / max(words, 1),
            "tokens": used.input_tokens + used.output_tokens, "cost": cost, "ai_calls": used.calls}


def report(results: list[dict], n_pages: int) -> str:
    out = [f"# Reader comparison ({n_pages} page{'s' if n_pages != 1 else ''})", "",
           "| Reader | Word error | Character error | Seconds per page | Words marked unsure | AI tokens | AI cost |",
           "| --- | --- | --- | --- | --- | --- | --- |"]
    for r in sorted(results, key=lambda r: r["wer"]):
        cost = "free" if not r["ai_calls"] else ("n/a (set a price)" if r["cost"] is None else f"${r['cost']:.4f}")
        out.append(f"| {r['name']} | {r['wer']:.1%} | {r['cer']:.1%} | {r['sec_per_page']:.1f} | {r['unsure']:.0%} | {r['tokens'] or '-'} | {cost} |")
    out += ["", "Word error: 0% is perfect. Words marked unsure are the ones the reader itself doubted; a good reader doubts the words it gets wrong.", "",
            "## Per page (word error)", "", "| Page | " + " | ".join(r["name"] for r in results) + " |", "| --- |" + " --- |" * len(results)]
    for i, (name, *_rest) in enumerate(results[0]["rows"]):
        out.append(f"| {name} | " + " | ".join(f"{r['rows'][i][1]:.0%}" for r in results) + " |")
    out += ["", "Judging: a reader with a word error above about 20% will send many answers to teachers. "
                "Compare the readers on the messy pages, not the tidy ones."]
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m app.bench", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pages", help="folder of page images/PDFs, each with a typed .txt beside it")
    ap.add_argument("--readers", default="tesseract", help="comma separated: tesseract, trocr, ai (default: tesseract)")
    ap.add_argument("--limit", type=int, default=0, help="only use the first N pages")
    ap.add_argument("--no-preprocess", action="store_true", help="skip the straighten/clean-up step")
    ap.add_argument("--out", help="also write the report to this file")
    ap.add_argument("--demo", action="store_true", help="use generated printed pages (a check that the tool works)")
    args = ap.parse_args(argv)
    tmp = None
    if args.demo:
        tmp = tempfile.TemporaryDirectory()
        folder = Path(tmp.name)
        make_demo(folder)
    elif args.pages:
        folder = Path(args.pages)
    else:
        ap.print_usage()
        print("Give --pages FOLDER, or --demo.")
        return 2
    if not folder.is_dir():
        print(f"Folder not found: {folder}")
        return 2
    pairs = find_pairs(folder)[: args.limit or None]
    if not pairs:
        print(f"No page + .txt pairs found in {folder}. Name them like page1.jpg and page1.txt.")
        return 2
    results = []
    for name in [n.strip() for n in args.readers.split(",") if n.strip()]:
        try:
            reader = build_reader(name)
            print(f"Reading {len(pairs)} page(s) with {reader.name} ...", file=sys.stderr)
            results.append(run_reader(reader, pairs, not args.no_preprocess))
        except ProviderError as exc:
            print(f"Skipping {name}: {exc}", file=sys.stderr)
    if not results:
        print("No reader could run.")
        return 1
    text = report(results, len(pairs))
    print(text)
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
        print(f"\nSaved to {args.out}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
