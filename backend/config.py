"""Configuration module for DIVYAM backend.

Loads environment variables from a local `.env` file (if present) and exposes
server-side settings. API keys always remain on the server and are never sent
to the browser (Table 2: Security).
"""

from __future__ import annotations

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
UPLOAD_DIR = DATA_DIR / "tmp_uploads"
SAMPLE_DIR = BASE_DIR / "sample_data"
FRONTEND_DIR = BASE_DIR / "frontend"
DB_PATH = DATA_DIR / "divyam.db"

# Ensure runtime directories exist
DATA_DIR.mkdir(parents=True, exist_ok=True)
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

# Load .env file if python-dotenv is installed
try:
    from dotenv import load_dotenv

    env_path = BASE_DIR / ".env"
    if env_path.exists():
        load_dotenv(env_path)
except ImportError:
    pass

# Upload & generation limits
MAX_PDF_SIZE_MB = int(os.getenv("MAX_PDF_SIZE_MB", "15"))
MAX_PDF_SIZE_BYTES = MAX_PDF_SIZE_MB * 1024 * 1024
MIN_QUESTION_COUNT = 1
MAX_QUESTION_COUNT = 30
CHUNK_SIZE_WORDS = int(os.getenv("CHUNK_SIZE_WORDS", "800"))
CHUNK_OVERLAP_WORDS = int(os.getenv("CHUNK_OVERLAP_WORDS", "80"))

# Server-side LLM API settings (optional; falls back to Local NLP Engine)
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip()

GROQ_API_KEY = os.getenv("GROQ_API_KEY", "").strip()
GROQ_MODEL = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile").strip()

OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "").strip()
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-4o-mini").strip()
OPENAI_BASE_URL = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1").strip().rstrip("/")

LLM_REQUEST_TIMEOUT_SEC = float(os.getenv("LLM_REQUEST_TIMEOUT_SEC", "30"))


def get_configured_llm_provider() -> str | None:
    """Return the first configured server-side LLM provider name, or None."""
    if GEMINI_API_KEY:
        return "gemini"
    if GROQ_API_KEY:
        return "groq"
    if OPENAI_API_KEY:
        return "openai"
    return None
