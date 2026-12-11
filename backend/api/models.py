from sqlalchemy import Boolean, Column, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.sql import func
from backend.api.database import Base

class EvaluationRecord(Base):
    """
    SQLAlchemy Model representing the 'evaluations' table in our SQLite database.
    """
    __tablename__ = "evaluations"

    id = Column(Integer, primary_key=True, index=True)
    
    # Required inputs
    question = Column(Text, nullable=False)
    ai_response = Column(Text, nullable=False)
    
    # Optional inputs
    reference_answer = Column(Text, nullable=True)
    source_document = Column(Text, nullable=True)
    
    # State and Results
    status = Column(String, default="pending", index=True)
    result_json = Column(Text, nullable=True)

    # Caching Layer
    input_hash = Column(String(64), index=True, nullable=True)
    is_cached = Column(Boolean, default=False, nullable=False)
    
    # Batch Processing
    batch_id = Column(String, index=True, nullable=True)
    batch_webhook_url = Column(String, nullable=True)
    batch_webhook_secret_hash = Column(String(64), nullable=True)

    # Aggregation Columns
    final_score = Column(Float, nullable=True)
    score_relevance = Column(Float, nullable=True)
    score_accuracy = Column(Float, nullable=True)
    score_completeness = Column(Float, nullable=True)
    score_hallucination = Column(Float, nullable=True)
    
    # Timestamps
    created_at = Column(DateTime(timezone=True), server_default=func.now(), index=True)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class GoldenBenchmark(Base):
    """
    SQLAlchemy Model representing the 'golden_benchmarks' table for regression tracking.
    """
    __tablename__ = "golden_benchmarks"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False, index=True)
    description = Column(Text, nullable=True)
    batch_id = Column(String, nullable=False, index=True)
    
    # Baseline Aggregated Metrics
    total_records = Column(Integer, default=0, nullable=False)
    avg_final_score = Column(Float, nullable=False)
    avg_accuracy = Column(Float, nullable=False)
    avg_relevance = Column(Float, nullable=False)
    avg_completeness = Column(Float, nullable=False)
    avg_hallucination = Column(Float, nullable=False)
    pass_rate = Column(Float, nullable=False)

    # Timestamps
    created_at = Column(DateTime(timezone=True), server_default=func.now(), index=True)


class User(Base):
    """An invited person who may sign in to the web UI (no public sign-up)."""
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    email = Column(String(320), unique=True, nullable=False, index=True)  # stored lower-case
    name = Column(String(200), nullable=True)
    password_hash = Column(String(255), nullable=True)   # None = Google sign-in only
    google_sub = Column(String(255), unique=True, nullable=True)  # Google account id, linked on first Google sign-in
    is_active = Column(Boolean, default=True, nullable=False)
    failed_logins = Column(Integer, default=0, nullable=False)
    locked_until = Column(DateTime, nullable=True)
    last_login_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class UserSession(Base):
    """A signed-in browser. Only the SHA-256 of the cookie token is stored."""
    __tablename__ = "user_sessions"

    id = Column(Integer, primary_key=True, index=True)
    token_hash = Column(String(64), unique=True, nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    created_at = Column(DateTime, nullable=False)
    expires_at = Column(DateTime, nullable=False, index=True)
    user_agent = Column(String(300), nullable=True)
