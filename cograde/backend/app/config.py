"""Runtime configuration, read from environment variables."""
from __future__ import annotations

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("COGRADE_DATA_DIR", BASE_DIR / "data"))
UPLOAD_DIR = DATA_DIR / "uploads"
DATABASE_URL = os.environ.get("COGRADE_DATABASE_URL", f"sqlite:///{DATA_DIR / 'cograde.db'}")

# JWT. The default secret is only acceptable for local demos.
JWT_SECRET = os.environ.get("COGRADE_JWT_SECRET", "dev-only-change-me-please-0123456789")
# Encrypts stored AI API keys. Set this in production; it falls back to the JWT secret so a demo works out of the box.
# If it changes, saved keys can no longer be read and their owners are asked to enter them again.
SECRET_KEY = os.environ.get("COGRADE_SECRET_KEY", "") or JWT_SECRET
JWT_ALGORITHM = "HS256"
JWT_EXPIRE_MINUTES = int(os.environ.get("COGRADE_JWT_EXPIRE_MINUTES", "720"))

# AI engine: "auto" picks the first configured of Claude / Gemini / generic OpenAI-compatible, else the
# offline baseline. Or force one: "claude", "gemini", "openai", "local".
AI_MODE = os.environ.get("COGRADE_AI", "auto").lower()
# Model id for the chosen engine. Claude defaults to the cheapest current model; Gemini and
# OpenAI-compatible engines need it set explicitly (model ids change; check the provider's model list).
MODEL = os.environ.get("COGRADE_MODEL", "").strip()
DEFAULT_CLAUDE_MODEL = "claude-haiku-5-5"
CLAUDE_EFFORT = os.environ.get("COGRADE_EFFORT", "medium")  # low|medium|high|xhigh|max, "" to omit
GEMINI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai/"
OPENAI_BASE_URL = os.environ.get("COGRADE_OPENAI_BASE_URL", "").strip()  # e.g. http://localhost:11434/v1 for Ollama

# Cost control: pages are downscaled before being sent (fewer image tokens = lower bill).
IMAGE_MAX_SIDE = int(os.environ.get("COGRADE_IMAGE_MAX_SIDE", "1600"))
IMAGE_QUALITY = int(os.environ.get("COGRADE_IMAGE_QUALITY", "80"))

# USD per million tokens (input, output), used only to show an estimated cost. Known Claude models are built in;
# set both variables to price any other model. Check your provider's current price list.
KNOWN_PRICES = {"claude-haiku-5-5": (0.10, 0.50), "claude-sonnet-5-5": (2.0, 10.0), "claude-opus-5-5": (4.0, 20.0)}


def price_for(model: str) -> tuple[float, float] | None:
    try:
        return float(os.environ["COGRADE_PRICE_IN_PER_M"]), float(os.environ["COGRADE_PRICE_OUT_PER_M"])
    except (KeyError, ValueError):
        return KNOWN_PRICES.get(model)


# Handwriting reader: ai (the AI model reads, default), tesseract or trocr (free, run on this server). The admin can change
# it in the app; this is the starting value.
READER = os.environ.get("COGRADE_READER", "ai").lower()

# Safety thresholds. The system never guesses on handwriting it cannot read.
OCR_CONFIDENCE_THRESHOLD = float(os.environ.get("COGRADE_OCR_THRESHOLD", "0.75"))
UNCERTAIN_TOKEN_FRACTION = float(os.environ.get("COGRADE_UNCERTAIN_FRACTION", "0.05"))
GRADE_REVIEW_THRESHOLD = float(os.environ.get("COGRADE_GRADE_REVIEW_THRESHOLD", "0.6"))
MIN_PAGE_QUALITY = float(os.environ.get("COGRADE_MIN_PAGE_QUALITY", "0.25"))

MAX_UPLOAD_MB = int(os.environ.get("COGRADE_MAX_UPLOAD_MB", "40"))
PDF_RENDER_DPI = int(os.environ.get("COGRADE_PDF_DPI", "200"))

# Where the built frontend lives (served by FastAPI when present).
FRONTEND_DIST = Path(os.environ.get("COGRADE_FRONTEND_DIST", BASE_DIR.parent / "frontend" / "dist"))


def ensure_dirs() -> None:
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
