import pytest
from fastapi.testclient import TestClient

from backend.models import db
from main import create_app


@pytest.fixture
def temp_db(tmp_path, monkeypatch):
    """Point the application at an empty, fully initialised SQLite database."""
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "astm.db")
    db.init_db()
    return db


@pytest.fixture
def client(temp_db):
    """HTTP client for the full application backed by the temporary database."""
    return TestClient(create_app())
