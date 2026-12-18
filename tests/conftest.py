"""Shared pytest fixtures.

- An in-memory SQLite database (StaticPool keeps one connection, so every session sees
  the same data); each test runs in a transaction that is rolled back afterwards.
- `client`: a FastAPI TestClient whose get_db dependency uses that database.
- `mock_llm`: patches the LLM call so no test reaches a real provider.
- Sign-in is switched off for these suites; tests/test_auth.py turns it on.
"""
import os
import sys
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

# Existing tests exercise the API without signing in; tests/test_auth.py turns sign-in on.
os.environ["ARVS_AUTH_REQUIRED"] = "false"

# Ensure project root is in sys.path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend.api import models
from backend.api.database import get_db
from backend.api.main import app

# In-memory SQLite for testing
SQLALCHEMY_DATABASE_URL = "sqlite:///:memory:"

engine = create_engine(
    SQLALCHEMY_DATABASE_URL,
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

@pytest.fixture(scope="session", autouse=True)
def setup_database():
    """Create test tables once for the test session."""
    models.Base.metadata.create_all(bind=engine)
    yield
    models.Base.metadata.drop_all(bind=engine)

@pytest.fixture
def db_session():
    """Yields a clean database session per test, rolling back at end."""
    connection = engine.connect()
    transaction = connection.begin()
    session = TestingSessionLocal(bind=connection)

    yield session

    session.close()
    transaction.rollback()
    connection.close()

@pytest.fixture
def client(db_session):
    """FastAPI TestClient with overridden get_db dependency."""
    def override_get_db():
        try:
            yield db_session
        finally:
            pass

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()

@pytest.fixture
def mock_llm():
    """Helper fixture to mock _call_llm_json across agent modules."""
    with patch("backend.core.agents.utils._call_llm_json") as mock:
        yield mock
