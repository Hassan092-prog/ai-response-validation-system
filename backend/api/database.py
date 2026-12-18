"""SQLAlchemy engine, session factory and declarative base for the SQLite database."""
from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base, sessionmaker

from backend.core import config
from backend.core.config import logger

try:
    logger.info("Initializing database connection...")
    # SQLite connections normally refuse use from other threads. FastAPI's threadpool and
    # the background evaluation threads share this engine, so that check is turned off;
    # each thread still uses its own session.
    engine = create_engine(config.DATABASE_URL, connect_args={"check_same_thread": False})
    logger.info(f"Database engine created at {config.DATABASE_URL}")
except Exception as e:
    logger.error(f"Failed to initialize database: {e}")
    raise

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


def get_db():
    """FastAPI dependency: one session per request, always closed afterwards."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
