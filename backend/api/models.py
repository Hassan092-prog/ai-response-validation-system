"""Database tables (SQLAlchemy ORM).

Tables are created at startup with Base.metadata.create_all, which adds missing tables
but never changes existing ones; older databases are upgraded with scripts/migrate_*.py.
"""
from sqlalchemy import Boolean, Column, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.sql import func

from backend.api.database import Base


class EvaluationRecord(Base):
    """One evaluated answer: a single evaluation, a batch row, or a cached replay of either."""

    __tablename__ = "evaluations"

    id = Column(Integer, primary_key=True, index=True)

    # Inputs
    question = Column(Text, nullable=False)
    ai_response = Column(Text, nullable=False)
    reference_answer = Column(Text, nullable=True)
    source_document = Column(Text, nullable=True)

    # Lifecycle: pending -> (processing, batches only) -> completed | failed
    status = Column(String, default="pending", index=True)
    result_json = Column(Text, nullable=True)  # the full verdict object as JSON text

    # Cache (backend/core/cache.py)
    input_hash = Column(String(64), index=True, nullable=True)  # SHA-256 of the normalised inputs
    is_cached = Column(Boolean, default=False, nullable=False)  # True for replays of an earlier result

    # Batch processing; NULL batch_id means a single evaluation
    batch_id = Column(String, index=True, nullable=True)
    batch_webhook_url = Column(String, nullable=True)
    batch_webhook_secret_hash = Column(String(64), nullable=True)  # SHA-256 only; the secret itself is not stored

    # Scores copied out of result_json so analytics can aggregate them in SQL.
    # final_score is 0-100; the four dimension scores are 1-5 (5 = best, including hallucination).
    final_score = Column(Float, nullable=True)
    score_relevance = Column(Float, nullable=True)
    score_accuracy = Column(Float, nullable=True)
    score_completeness = Column(Float, nullable=True)
    score_hallucination = Column(Float, nullable=True)

    created_at = Column(DateTime(timezone=True), server_default=func.now(), index=True)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class GoldenBenchmark(Base):
    """A saved snapshot of one batch's averages, used as the baseline for regression checks."""

    __tablename__ = "golden_benchmarks"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False, index=True)
    description = Column(Text, nullable=True)
    batch_id = Column(String, nullable=False, index=True)

    # Averages over the batch's completed rows at the time it was saved
    total_records = Column(Integer, default=0, nullable=False)
    avg_final_score = Column(Float, nullable=False)
    avg_accuracy = Column(Float, nullable=False)
    avg_relevance = Column(Float, nullable=False)
    avg_completeness = Column(Float, nullable=False)
    avg_hallucination = Column(Float, nullable=False)
    pass_rate = Column(Float, nullable=False)  # % of rows with final_score >= 70

    created_at = Column(DateTime(timezone=True), server_default=func.now(), index=True)


class User(Base):
    """An invited person who may sign in to the web UI (there is no public sign-up)."""

    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    email = Column(String(320), unique=True, nullable=False, index=True)  # stored lower-case
    name = Column(String(200), nullable=True)
    password_hash = Column(String(255), nullable=True)  # scrypt; None = Google sign-in only
    google_sub = Column(String(255), unique=True, nullable=True)  # Google account id, linked on first Google sign-in
    is_active = Column(Boolean, default=True, nullable=False)
    failed_logins = Column(Integer, default=0, nullable=False)
    locked_until = Column(DateTime, nullable=True)  # naive UTC
    last_login_at = Column(DateTime, nullable=True)  # naive UTC
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class UserSession(Base):
    """A signed-in browser. Only the SHA-256 of the cookie token is stored."""

    __tablename__ = "user_sessions"

    id = Column(Integer, primary_key=True, index=True)
    token_hash = Column(String(64), unique=True, nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    created_at = Column(DateTime, nullable=False)  # naive UTC
    expires_at = Column(DateTime, nullable=False, index=True)  # naive UTC
    user_agent = Column(String(300), nullable=True)
