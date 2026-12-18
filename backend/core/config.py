"""Central settings for the backend, read once from environment variables at import time.

Every setting has a default that works for local development. Docker overrides the
paths (see the Dockerfile and docker-compose.yml) so that all state lives on the
`/app/data` volume and the root filesystem can stay read-only.
"""
import logging
import os
from pathlib import Path


def _env_flag(name: str, default: bool) -> bool:
    """Reads a yes/no environment variable. Unset or empty means `default`;
    "0", "false", "no" and "off" (any case) mean False; anything else means True."""
    value = os.getenv(name)
    if value is None or not value.strip():
        return default
    return value.strip().lower() not in ("0", "false", "no", "off")


# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
# Project root: this file is backend/core/config.py, so go up three levels.
BASE_DIR = Path(__file__).resolve().parent.parent.parent
# All persistent data (SQLite file, Chroma index, weights). Docker points this at a volume.
DATA_DIR = Path(os.getenv("ARVS_DATA_DIR", str(BASE_DIR / "data")))
os.makedirs(DATA_DIR, exist_ok=True)

# ---------------------------------------------------------------------------
# Relational database (SQLite via SQLAlchemy)
# ---------------------------------------------------------------------------
SQLITE_DB_PATH = DATA_DIR / "evaluations.db"
DATABASE_URL = f"sqlite:///{SQLITE_DB_PATH}"

# ---------------------------------------------------------------------------
# Knowledge base (ChromaDB + embeddings)
# ---------------------------------------------------------------------------
CHROMA_DB_DIR = DATA_DIR / "chroma_db"
EMBEDDING_MODEL = "all-MiniLM-L6-v2"  # display name; the model itself is Chroma's ONNX build
# Folder holding a pre-downloaded copy of the ONNX model. Empty = Chroma's default cache
# (~/.cache/chroma), which downloads on first use. The Docker image bakes the model in.
EMBEDDING_MODEL_DIR = os.getenv("ARVS_EMBEDDING_MODEL_DIR", "")

# Chunking for uploaded documents, measured in WORDS (not model tokens).
# Note: MiniLM reads at most 256 tokens, so text far past ~200 words in one chunk
# does not influence that chunk's embedding.
CHUNK_SIZE = 512
CHUNK_OVERLAP = 50

# ---------------------------------------------------------------------------
# Sign-in for the web UI (see backend/api/security.py)
# ---------------------------------------------------------------------------
# On by default. Set ARVS_AUTH_REQUIRED=false only for local development.
AUTH_REQUIRED = _env_flag("ARVS_AUTH_REQUIRED", True)
# Secure cookies are only sent over HTTPS (browsers also accept them on http://localhost).
COOKIE_SECURE = _env_flag("ARVS_COOKIE_SECURE", True)
SESSION_DAYS = int(os.getenv("ARVS_SESSION_DAYS", "7"))
# Public address of the site, e.g. https://ai-validation.example.com. Used to build the
# Google redirect URL and to accept that Origin on write requests.
PUBLIC_URL = os.getenv("ARVS_PUBLIC_URL", "").strip().rstrip("/")
# Google sign-in is shown only when both values (and PUBLIC_URL) are set.
GOOGLE_CLIENT_ID = os.getenv("ARVS_GOOGLE_CLIENT_ID", "").strip()
GOOGLE_CLIENT_SECRET = os.getenv("ARVS_GOOGLE_CLIENT_SECRET", "").strip()

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------
# Logs always go to stderr. ARVS_LOG_FILE adds a file; an empty value (as in Docker)
# keeps logging to stderr only, where `docker logs` picks it up.
_LOG_FORMAT = "%(asctime)s - %(name)s - %(levelname)s - %(message)s"
_log_file_setting = os.getenv("ARVS_LOG_FILE", str(BASE_DIR / "app.log"))
LOG_FILE = Path(_log_file_setting) if _log_file_setting.strip() else None

_log_handlers: list[logging.Handler] = [logging.StreamHandler()]
if LOG_FILE:
    _log_handlers.insert(0, logging.FileHandler(LOG_FILE))
# The handlers sit on the root logger, so every module's logger (including this
# project's named logger below) writes to them exactly once.
logging.basicConfig(level=logging.INFO, format=_LOG_FORMAT, handlers=_log_handlers, force=True)

logger = logging.getLogger("AI-Response-Validation")
logger.setLevel(logging.INFO)
