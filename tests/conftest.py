import pytest
from fastapi.testclient import TestClient

from backend.api.security import API_KEY_ENV_VAR, API_KEY_HEADER
from backend.models import db
from main import create_app

TEST_API_KEY = "test-api-key"


@pytest.fixture
def temp_db(tmp_path, monkeypatch):
    """Point the application at an empty, fully initialised SQLite database."""
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "astm.db")
    db.init_db()
    return db


@pytest.fixture
def api_key(monkeypatch):
    """Configure the server-side API key for the duration of a test."""
    monkeypatch.setenv(API_KEY_ENV_VAR, TEST_API_KEY)
    return TEST_API_KEY


@pytest.fixture
def client(temp_db, api_key):
    """Authenticated HTTP client for the full application backed by the temporary database."""
    return TestClient(create_app(), headers={API_KEY_HEADER: api_key})


@pytest.fixture
def anonymous_client(temp_db, api_key):
    """HTTP client that sends no API key."""
    return TestClient(create_app())
