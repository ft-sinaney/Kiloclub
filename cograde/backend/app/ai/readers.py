"""Handwriting readers: turn a scanned page into text without an AI model, so reading is free.

The camp chooses one reader (admin, AI engine page):
  ai         a vision AI model reads the page (default; best on messy handwriting, costs a few cents per sheet)
  tesseract  Tesseract OCR on this server. Free and fast. Good on printed or very neat writing, weak on handwriting
  trocr      Microsoft TrOCR, a handwriting model. Free, but needs extra installs and is slower

Whatever reads the page, the same safety rules apply afterwards: unsure words are marked, low confidence or unreadable
text sends the question to the teacher with no AI marks, and the teacher sees the scan next to the reading.
"""
from __future__ import annotations

import csv
import io
import os
import re
import shutil
import subprocess
import tempfile
import threading
from dataclasses import dataclass, field
from importlib.util import find_spec

import cv2
import numpy as np

from .. import config
from .textutil import analyse_markers, split_answer_spans, strip_markers
from .types import ProviderError, QuestionSpec, TranscribedAnswer

UNCERTAIN_BELOW = 0.60   # a word or line read with less confidence than this is marked [?word?]
ILLEGIBLE_BELOW = 0.25   # below this it is marked [illegible]


class ReaderError(ProviderError):
    """The reader could not run (not installed, crashed). The message is safe to show to a teacher."""


@dataclass
class ReadLine:
    text: str
    conf: float                                  # 0..1
    words: list[tuple[str, float]] = field(default_factory=list)   # word-level confidences, when the engine gives them
    box: tuple[int, int, int, int] | None = None                    # (x0, y0, x1, y1) on the page, when the engine knows it


@dataclass
class Reading:
    lines: list[ReadLine]
    plain: str                                   # the text as read, without uncertainty markers


# ---- the engines -----------------------------------------------------------------------------

class Reader:
    id = ""
    label = ""

    def available(self) -> tuple[bool, str]:
        raise NotImplementedError

    def read_page(self, png: bytes) -> list[ReadLine]:
        raise NotImplementedError


class TesseractReader(Reader):
    id, label = "tesseract", "Tesseract (free, runs on this server)"
    name = "tesseract"

    def available(self) -> tuple[bool, str]:
        if shutil.which("tesseract"):
            return True, ""
        return False, "Install Tesseract on the server: `sudo apt install tesseract-ocr` (Linux), `brew install tesseract` (Mac), or the Windows installer from the Tesseract project."

    def read_page(self, png: bytes) -> list[ReadLine]:
        ok, hint = self.available()
        if not ok:
            raise ReaderError("Tesseract is not installed on this server. " + hint)
        fd, path = tempfile.mkstemp(suffix=".png")
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(png)
            run = subprocess.run(["tesseract", path, "stdout", "--psm", "6", "-l", "eng", "tsv"],
                                 capture_output=True, text=True, timeout=180)
        except subprocess.TimeoutExpired as exc:
            raise ReaderError("Tesseract took too long on this page.") from exc
        finally:
            os.unlink(path)
        if run.returncode != 0:
            raise ReaderError("Tesseract failed on this page: " + run.stderr.strip()[:200])
        return self._parse(run.stdout)

    @staticmethod
    def _parse(tsv: str) -> list[ReadLine]:
        lines: dict[tuple, list[tuple[str, float]]] = {}
        boxes: dict[tuple, list[int]] = {}
        for r in csv.DictReader(io.StringIO(tsv), delimiter="\t", quoting=csv.QUOTE_NONE):
            text = (r.get("text") or "").strip()
            try:
                conf = float(r["conf"])
            except (KeyError, TypeError, ValueError):
                continue
            if text and conf >= 0:
                key = (r["block_num"], r["par_num"], r["line_num"])
                lines.setdefault(key, []).append((text, conf / 100.0))
                try:
                    x, y, bw, bh = (int(r[k]) for k in ("left", "top", "width", "height"))
                    b = boxes.setdefault(key, [x, y, x + bw, y + bh])
                    b[:] = [min(b[0], x), min(b[1], y), max(b[2], x + bw), max(b[3], y + bh)]
                except (KeyError, TypeError, ValueError):
                    pass
        out = []
        for key, words in lines.items():
            total = sum(len(w) for w, _ in words) or 1
            box = tuple(boxes[key]) if key in boxes else None
            out.append(ReadLine(" ".join(w for w, _ in words), sum(len(w) * c for w, c in words) / total, words, box))
        return out


def segment_lines(png: bytes, min_height: int = 14) -> list[tuple[int, int, int, int]]:
    """Find the lines of writing on a page: (y0, y1, x0, x1) boxes, top to bottom. Ruled-paper lines are removed first."""
    gray = cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_GRAYSCALE)
    if gray is None:
        return []
    h, w = gray.shape
    _, ink = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    rules = cv2.morphologyEx(ink, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (max(w // 5, 40), 1)))
    ink = cv2.subtract(ink, cv2.dilate(rules, np.ones((3, 1), np.uint8)))      # notebook rules are not writing
    ink = cv2.morphologyEx(ink, cv2.MORPH_OPEN, np.ones((2, 2), np.uint8))      # specks
    profile = np.convolve((ink > 0).sum(axis=1).astype(float), np.ones(5) / 5, mode="same")
    on = profile > max(2.0, 0.004 * w)
    boxes, y = [], 0
    while y < h:
        if on[y]:
            y0 = y
            while y < h and (on[y] or (y + 1 < h and on[y + 1:y + 6].any())):   # bridge small gaps inside a line
                y += 1
            y1 = y
            band = ink[y0:y1]
            cols = np.where((band > 0).sum(axis=0) > 0)[0]
            if y1 - y0 >= min_height and len(cols) > 8:
                pad = 4
                boxes.append((max(y0 - pad, 0), min(y1 + pad, h), max(int(cols[0]) - pad, 0), min(int(cols[-1]) + pad, w)))
        y += 1
    return boxes


class TrocrReader(Reader):
    """Microsoft TrOCR reads one line of handwriting at a time, so the page is cut into lines first."""

    id, label = "trocr", "TrOCR (free handwriting model, slower)"
    _lock = threading.Lock()
    _loaded: dict[str, tuple] = {}

    def __init__(self, model_name: str | None = None, batch_size: int = 8):
        self.model_name = model_name or os.environ.get("COGRADE_TROCR_MODEL", "microsoft/trocr-base-handwritten")
        self.batch_size = batch_size
        self.name = f"trocr ({self.model_name.split('/')[-1]})"

    def available(self) -> tuple[bool, str]:
        if find_spec("transformers") and find_spec("torch"):
            return True, ""
        return False, ("Install on the server: `pip install torch transformers`. The first use downloads the model (about 1 GB) "
                       f"from huggingface.co. Set COGRADE_TROCR_MODEL to use another one (now {self.model_name}).")

    def _load(self):
        with self._lock:
            if self.model_name not in self._loaded:
                from transformers import TrOCRProcessor, VisionEncoderDecoderModel

                processor = TrOCRProcessor.from_pretrained(self.model_name)
                model = VisionEncoderDecoderModel.from_pretrained(self.model_name).eval()
                self._loaded[self.model_name] = (processor, model)
            return self._loaded[self.model_name]

    @staticmethod
    def _np(x):
        return x.detach().cpu().numpy() if hasattr(x, "detach") else np.asarray(x)

    def read_page(self, png: bytes) -> list[ReadLine]:
        ok, hint = self.available()
        if not ok:
            raise ReaderError("TrOCR is not installed on this server. " + hint)
        boxes = segment_lines(png)
        if not boxes:
            return []
        page = cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_COLOR)
        crops = [cv2.cvtColor(page[y0:y1, x0:x1], cv2.COLOR_BGR2RGB) for y0, y1, x0, x1 in boxes]
        try:
            processor, model = self._load()
            out: list[ReadLine] = []
            for i in range(0, len(crops), self.batch_size):
                batch = crops[i:i + self.batch_size]          # the processor accepts plain RGB arrays
                pixels = processor(images=batch, return_tensors="pt").pixel_values
                gen = model.generate(pixels, max_new_tokens=64, num_beams=1, return_dict_in_generate=True, output_scores=True)
                texts = processor.batch_decode(gen.sequences, skip_special_tokens=True)
                try:   # per-line confidence = average probability of the words the model chose
                    scores = self._np(model.compute_transition_scores(gen.sequences, gen.scores, normalize_logits=True))
                    confs = [float(np.exp(np.mean(r[np.isfinite(r)]))) if np.isfinite(r).any() else 0.0 for r in scores]
                except Exception:
                    confs = [0.5] * len(texts)       # unknown: treated as unsure, never as certain
                out += [ReadLine(t.strip(), min(max(c, 0.0), 1.0), box=(bx[2], bx[0], bx[3], bx[1]))   # segment_lines gives (y0, y1, x0, x1)
                        for t, c, bx in zip(texts, confs, boxes[i:i + self.batch_size]) if t.strip()]
            return out
        except ReaderError:
            raise
        except Exception as exc:
            raise ReaderError(f"TrOCR could not read this page: {exc}") from exc


class AiReader(Reader):
    """A vision AI model reads the page. Used to compare it with the free readers (see bench.py)."""

    id, label = "ai", "AI vision model"

    def __init__(self, provider):
        self.provider, self.name = provider, f"ai {provider.name}"

    def available(self) -> tuple[bool, str]:
        return (True, "") if getattr(self.provider, "can_read_handwriting", False) else (False, "This engine cannot read images.")

    def read_page(self, png: bytes) -> list[ReadLine]:
        text, conf = self.provider.read_text(png)
        return [ReadLine(t, conf) for t in text.splitlines() if t.strip()]


REGISTRY = {"tesseract": TesseractReader, "trocr": TrocrReader}


def options() -> list[dict]:
    """Every choice with whether this server can use it right now."""
    out = [{"id": "ai", "label": "AI vision model (uses the AI key)", "available": True, "hint": "Best on messy handwriting. Costs a few cents per sheet."}]
    for cls in REGISTRY.values():
        ok, hint = cls().available()
        out.append({"id": cls.id, "label": cls.label, "available": ok, "hint": hint})
    return out


def get_reader(choice: str) -> Reader | None:
    """The free reader to use, or None to let the AI model read."""
    if choice in ("", "ai"):
        return None
    if choice not in REGISTRY:
        raise ReaderError(f"Unknown handwriting reader '{choice}'.")
    reader = REGISTRY[choice]()
    ok, hint = reader.available()
    if not ok:
        raise ReaderError(f"The handwriting reader '{choice}' is chosen but is not usable on this server. {hint}")
    return reader


# ---- from reader output to per-question answers ------------------------------------------------

_HEADING = re.compile(r"^\(?[Qq]?\.?\s*\d{1,2}[a-z]?[\.\):]?$")


def _suspicious_fraction(text: str) -> float:
    """Share of 'words' that cannot be real: no vowel, letters mixed with digits, or one character repeated.
    Garbled handwriting reading looks like this, and OCR confidence alone does not always catch it."""
    toks = re.findall(r"[A-Za-z0-9']+", text)
    toks = [t for t in toks if len(t) >= 3]
    if len(toks) < 5:
        return 0.0
    bad = sum(1 for t in toks if not re.search(r"[aeiouyAEIOUY]", t) or (re.search(r"\d", t) and re.search(r"[A-Za-z]", t)) or re.search(r"(.)\1{3,}", t))
    return bad / len(toks)


def render_line(line: ReadLine) -> str:
    """The line as text, with [?word?] and [illegible] marking what the reader was unsure about."""
    def mark(text: str, conf: float, first: bool = False) -> str:
        if first and _HEADING.match(text):
            return text                                  # never hide a question number: the answer split depends on it
        if conf < ILLEGIBLE_BELOW:
            return "[illegible]"
        return f"[?{text}?]" if conf < UNCERTAIN_BELOW else text
    if line.words:
        return " ".join(mark(w, c, first=(i == 0)) for i, (w, c) in enumerate(line.words))
    parts = line.text.split(None, 1)
    if parts and _HEADING.match(parts[0]) and len(parts) == 2:
        return f"{parts[0]} {mark(parts[1], line.conf)}"
    return mark(line.text, line.conf)


def _inside(box: tuple[int, int, int, int], region: tuple[int, int, int, int]) -> float:
    """Share of `box`'s area that lies inside `region`."""
    ix = max(0, min(box[2], region[2]) - max(box[0], region[0]))
    iy = max(0, min(box[3], region[3]) - max(box[1], region[1]))
    area = max((box[2] - box[0]) * (box[3] - box[1]), 1)
    return ix * iy / area


def insert_drawings(lines: list[ReadLine], regions: list[tuple[int, int, int, int]]) -> list[ReadLine]:
    """Put a [diagram] line where a drawing is, and drop the lines the reader 'read' inside it (the labels and the
    strokes it mistook for letters). A free reader cannot describe a drawing, so the note has no description.
    Readers that do not know where a line is (the AI reader) are left alone; the AI writes its own [diagram: ...]."""
    if not regions or any(l.box is None for l in lines):
        return lines
    kept = [l for l in lines if not any(_inside(l.box, r) >= 0.5 for r in regions)]
    notes = [ReadLine("[diagram]", 1.0, box=r) for r in regions]
    return sorted(kept + notes, key=lambda l: l.box[1])


def read_pages(reader: Reader, pages: list[bytes], drawings: list[list[tuple[int, int, int, int]]] | None = None) -> Reading:
    """Read every page in order. `drawings` = the drawing regions found on each page (see documents.detect_drawings);
    found here when not given."""
    from .documents import detect_drawings

    lines: list[ReadLine] = []
    for n, png in enumerate(pages):
        page_lines = reader.read_page(png)
        regions = drawings[n] if drawings is not None and n < len(drawings) else detect_drawings(png)[0]
        lines += insert_drawings(page_lines, regions)
    return Reading(lines, "\n".join(l.text for l in lines))


def answers_from_reading(reading: Reading, questions: list[QuestionSpec]) -> dict[str, TranscribedAnswer]:
    """Split the text a reader produced into answers by question number, and score how far each can be trusted."""
    rendered = [render_line(l) for l in reading.lines]
    plain = [strip_markers(r) for r in rendered]
    spans = {num: (s, e, col) for num, s, e, col in split_answer_spans(plain, [q.number for q in questions])}
    out: dict[str, TranscribedAnswer] = {}
    for q in questions:
        if q.number not in spans:
            out[q.number] = TranscribedAnswer(q.number, False, "", 0.0)
            continue
        start, end, col = spans[q.number]
        body = "\n".join([rendered[start][col:], *rendered[start + 1:end]]).strip()
        weights = [max(len(reading.lines[i].text), 1) for i in range(start, end)]
        conf = sum(w * reading.lines[i].conf for w, i in zip(weights, range(start, end))) / sum(weights)
        conf *= 1 - min(1.5 * _suspicious_fraction(strip_markers(body)), 0.9)
        out[q.number] = TranscribedAnswer(q.number, bool(body), body, round(max(conf, 0.0), 3))
    return out


def has_question_numbers(reading: Reading, questions: list[QuestionSpec]) -> bool:
    plain = [strip_markers(render_line(l)) for l in reading.lines]
    return bool(split_answer_spans(plain, [q.number for q in questions]))


def current_choice(db) -> str:
    """The reader the admin chose in the app, else the server's COGRADE_READER, else the AI model."""
    from ..models import AppSetting

    row = db.get(AppSetting, "reader")
    return (row.value if row and row.value else config.READER) or "ai"


def set_choice(db, choice: str, user) -> None:
    from ..models import AppSetting

    row = db.get(AppSetting, "reader")
    if row is None:
        row = AppSetting(key="reader")
        db.add(row)
    row.value, row.updated_by = choice, user.id
