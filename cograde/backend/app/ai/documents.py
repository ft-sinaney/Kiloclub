"""Turning uploads into page images and text, and cleaning scans before they are read.

Preprocessing (OpenCV):  grayscale -> deskew (projection-profile search) -> shadow/background
normalisation -> light denoise -> local contrast (CLAHE).  We deliberately do NOT hard-binarise:
vision models read grey-scale handwriting better than thresholded, broken strokes.

Quality scoring: sharpness, contrast and ink coverage produce a 0..1 score and a list of issues.
A page that scores poorly lowers trust in everything read from it.
"""
from __future__ import annotations

import io
from dataclasses import dataclass, field

import cv2
import numpy as np
import pymupdf

from .. import config
from .types import ProviderError

PDF_MAGIC = b"%PDF"
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff"}


@dataclass
class LoadedDocument:
    text: str = ""
    pages: list[bytes] = field(default_factory=list)  # PNG bytes, one per page/image
    has_text_layer: bool = False


def _decode(data: bytes) -> np.ndarray:
    arr = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    if arr is None:
        raise ProviderError("One of the uploaded images could not be opened. Use PNG, JPG or PDF.")
    return arr


def _png(img: np.ndarray) -> bytes:
    ok, buf = cv2.imencode(".png", img)
    if not ok:  # pragma: no cover
        raise ProviderError("Could not encode image")
    return buf.tobytes()


def jpeg_bytes(png: bytes, max_side: int | None = None, quality: int | None = None) -> bytes:
    """Smaller copy sent to the AI (PNG pages of a long script can blow the request size limit)."""
    max_side, quality = max_side or config.IMAGE_MAX_SIDE, quality or config.IMAGE_QUALITY
    img = cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_COLOR)
    h, w = img.shape[:2]
    scale = max_side / max(h, w)
    if scale < 1:
        img = cv2.resize(img, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA)
    ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, quality])
    return buf.tobytes()


def load_upload(filename: str, data: bytes, max_pages: int = 80) -> LoadedDocument:
    """PDF -> page images (+ text layer if it has one); image -> single page; txt -> text only."""
    name = filename.lower()
    if data[:4] == PDF_MAGIC or name.endswith(".pdf"):
        try:
            doc = pymupdf.open(stream=data, filetype="pdf")
        except Exception as exc:  # corrupt / encrypted
            raise ProviderError(f"Could not open PDF '{filename}': {exc}") from exc
        if doc.page_count > max_pages:
            raise ProviderError(f"'{filename}' has {doc.page_count} pages; the limit is {max_pages} per upload.")
        zoom = config.PDF_RENDER_DPI / 72
        texts, pages = [], []
        for page in doc:
            texts.append(page.get_text("text").strip())
            pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False)
            pages.append(pix.tobytes("png"))
        text = "\n".join(t for t in texts if t)
        return LoadedDocument(text=text, pages=pages, has_text_layer=len(text) > 40)
    if name.endswith((".txt", ".md")):
        return LoadedDocument(text=data.decode("utf-8", errors="replace"), pages=[], has_text_layer=True)
    if any(name.endswith(ext) for ext in IMAGE_EXTS) or data[:3] in (b"\xff\xd8\xff", b"\x89PN"):
        return LoadedDocument(text="", pages=[_png(_decode(data))], has_text_layer=False)
    raise ProviderError(f"Unsupported file type: {filename}. Use PDF, PNG, JPG or TXT.")


# ---- preprocessing ------------------------------------------------------------------------

def _estimate_skew(gray: np.ndarray) -> float:
    """Angle (degrees) to rotate by so text lines become horizontal. Projection-profile search."""
    h, w = gray.shape
    scale = 700 / max(h, w)
    small = cv2.resize(gray, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA) if scale < 1 else gray
    # ink = dark pixels after Otsu
    _, bw = cv2.threshold(small, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    if bw.mean() < 1:  # blank page
        return 0.0
    best_angle, best_score = 0.0, -1.0
    sh, sw = bw.shape
    center = (sw / 2, sh / 2)
    for angle in np.arange(-10, 10.01, 0.5):
        m = cv2.getRotationMatrix2D(center, float(angle), 1.0)
        rot = cv2.warpAffine(bw, m, (sw, sh), flags=cv2.INTER_NEAREST, borderValue=0)
        score = float(np.var(rot.sum(axis=1)))
        if score > best_score:
            best_angle, best_score = float(angle), score
    return best_angle


def _rotate(img: np.ndarray, angle: float) -> np.ndarray:
    h, w = img.shape[:2]
    m = cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1.0)
    return cv2.warpAffine(img, m, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)


def assess_quality(gray: np.ndarray) -> dict:
    h, w = gray.shape
    scale = 1200 / max(h, w)
    g = cv2.resize(gray, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA) if scale < 1 else gray
    lap = float(cv2.Laplacian(g, cv2.CV_64F).var())
    contrast = float(g.std())
    _, bw = cv2.threshold(g, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    ink = float((bw > 0).mean())
    issues: list[str] = []
    sharp_score = min(1.0, lap / 400.0)
    contrast_score = min(1.0, contrast / 60.0)
    if ink < 0.004:
        issues.append("page looks blank")
    if sharp_score < 0.3:
        issues.append("page looks blurry")
    if contrast_score < 0.4:
        issues.append("low contrast (faint ink or dim photo)")
    if ink > 0.45:
        issues.append("page is very dark")
    score = round(0.6 * sharp_score + 0.4 * contrast_score, 3)
    return {"score": score, "sharpness": round(sharp_score, 3), "contrast": round(contrast_score, 3),
            "ink": round(ink, 4), "issues": issues}


def preprocess_page(png: bytes) -> tuple[bytes, dict]:
    """Clean one page. Returns (processed PNG, quality report)."""
    img = _decode(png)
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    h, w = gray.shape
    if max(h, w) > 3000:  # photos from phones are huge; no benefit above ~3000px
        s = 3000 / max(h, w)
        gray = cv2.resize(gray, (int(w * s), int(h * s)), interpolation=cv2.INTER_AREA)

    quality = assess_quality(gray)  # judge the original capture, not the cleaned copy

    angle = _estimate_skew(gray)
    if abs(angle) >= 0.5:
        gray = _rotate(gray, angle)
    quality["deskew_degrees"] = round(angle, 1)

    # remove uneven lighting / shadows: divide by a heavily blurred copy of the page
    bh, bw_ = gray.shape
    small = cv2.resize(gray, (max(bw_ // 8, 1), max(bh // 8, 1)), interpolation=cv2.INTER_AREA)
    small = cv2.dilate(small, np.ones((9, 9), np.uint8))  # ignore ink, keep paper tone
    bg = cv2.resize(cv2.GaussianBlur(small, (0, 0), 6), (bw_, bh), interpolation=cv2.INTER_LINEAR)
    norm = cv2.divide(gray, np.maximum(bg, 1), scale=255)

    norm = cv2.medianBlur(norm, 3)
    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
    out = clahe.apply(norm)
    return _png(out), quality


def render_text_to_png(lines: list[str], width: int = 1100) -> bytes:  # used by tests/demo seeding
    """Draw text lines onto a white page (hand-ish script font). Test/demo helper only."""
    line_h = 46
    img = np.full((line_h * (len(lines) + 2), width, 3), 255, np.uint8)
    for i, line in enumerate(lines):
        cv2.putText(img, line, (30, line_h * (i + 1)), cv2.FONT_HERSHEY_SCRIPT_SIMPLEX, 1.0, (20, 20, 20), 2, cv2.LINE_AA)
    return _png(img)
