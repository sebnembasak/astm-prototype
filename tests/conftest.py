import pytest

from backend.models import db


@pytest.fixture
def temp_db(tmp_path, monkeypatch):
    """Point the application at an empty, fully initialised SQLite database."""
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "astm.db")
    db.init_db()
    return db
