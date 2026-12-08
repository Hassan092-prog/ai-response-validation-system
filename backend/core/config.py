import os
import logging
from pathlib import Path

# Base directories
# .parent goes to core/, .parent goes to backend/, .parent goes to root
BASE_DIR = Path(__file__).resolve().parent.parent.parent
# ARVS_DATA_DIR lets a container keep data on a mounted volume. Default unchanged.
DATA_DIR = Path(os.getenv("ARVS_DATA_DIR", str(BASE_DIR / "data")))

# Create data dir if it doesn't exist
os.makedirs(DATA_DIR, exist_ok=True)

# Database Configurations
SQLITE_DB_PATH = DATA_DIR / "evaluations.db"
DATABASE_URL = f"sqlite:///{SQLITE_DB_PATH}"

# ChromaDB Configurations
CHROMA_DB_DIR = DATA_DIR / "chroma_db"
EMBEDDING_MODEL = "all-MiniLM-L6-v2"
# Folder with Chroma's ONNX copy of the model; empty = Chroma's default cache (~/.cache/chroma)
EMBEDDING_MODEL_DIR = os.getenv("ARVS_EMBEDDING_MODEL_DIR", "")

# Ingestion settings
CHUNK_SIZE = 512
CHUNK_OVERLAP = 50

# Logging Configuration
# ARVS_LOG_FILE="" disables the file log (stdout only, e.g. in Docker). Default unchanged.
_log_file_setting = os.getenv("ARVS_LOG_FILE", str(BASE_DIR / "app.log"))
LOG_FILE = Path(_log_file_setting) if _log_file_setting.strip() else None
_log_handlers = [logging.StreamHandler()]
if LOG_FILE:
    _log_handlers.insert(0, logging.FileHandler(LOG_FILE))
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    handlers=_log_handlers,
    force=True
)
logger = logging.getLogger("AI-Response-Validation")
logger.setLevel(logging.INFO)
if LOG_FILE and not any(isinstance(h, logging.FileHandler) for h in logger.handlers):
    file_handler = logging.FileHandler(LOG_FILE)
    file_handler.setFormatter(logging.Formatter("%(asctime)s - %(name)s - %(levelname)s - %(message)s"))
    logger.addHandler(file_handler)
