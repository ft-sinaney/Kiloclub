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
JWT_ALGORITHM = "HS256"
JWT_EXPIRE_MINUTES = int(os.environ.get("COGRADE_JWT_EXPIRE_MINUTES", "720"))

# AI engine: "auto" (Claude when a key is present, else offline baseline), "claude", "local".
AI_MODE = os.environ.get("COGRADE_AI", "auto").lower()
CLAUDE_MODEL = os.environ.get("COGRADE_MODEL", "claude-opus-5-5")
CLAUDE_EFFORT = os.environ.get("COGRADE_EFFORT", "high")  # low|medium|high|xhigh|max, "" to omit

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
