import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.api import (
    router_conjunctions,
    router_ground_scheduling,
    router_maintenance,
    router_maneuver,
    router_maneuver_detection,
    router_propagate,
    router_ssa,
    router_tle,
)
from backend.models import db

ROUTERS = (
    router_tle, router_conjunctions, router_maneuver, router_maneuver_detection,
    router_propagate, router_ssa, router_ground_scheduling, router_maintenance,
)


@pytest.fixture
def temp_db(tmp_path, monkeypatch):
    """Point the application at an empty, fully initialised SQLite database."""
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "astm.db")
    db.init_db()
    return db


@pytest.fixture
def client(temp_db):
    """HTTP client for an app with every API router mounted on the temporary database."""
    app = FastAPI()
    for module in ROUTERS:
        app.include_router(module.router)
    return TestClient(app)
