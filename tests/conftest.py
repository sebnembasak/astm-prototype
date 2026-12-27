import time

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.api.security import API_KEY_ENV_VAR, API_KEY_HEADER
from backend.config import Settings, get_settings
from backend.models import db
from backend.services import build_services
from main import create_app

TEST_API_KEY = "test-api-key"


def _refuse(_transport, request):
    raise httpx.ConnectError(f"Tests must not contact {request.url.host}", request=request)


# Never undone, because a background thread can outlive its test.
httpx.HTTPTransport.handle_request = _refuse


@pytest.fixture(autouse=True)
def isolated_settings(tmp_path, monkeypatch):
    """Ignore the developer's environment and keep every test away from the real data directory."""
    monkeypatch.setitem(Settings.model_config, "env_file", None)
    for name in Settings.model_fields:
        monkeypatch.delenv(f"ASTM_{name.upper()}", raising=False)
    monkeypatch.setenv("ASTM_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("ASTM_SNAPSHOT_URL", "")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture(autouse=True)
def no_startup_jobs(monkeypatch):
    """Keep started applications from downloading data in the background."""
    monkeypatch.setattr("main.queue_startup_jobs", lambda *_: None)


@pytest.fixture
def set_env(monkeypatch):
    """Set an environment variable and make the settings pick it up."""
    def _set(name, value):
        monkeypatch.setenv(name, value)
        get_settings.cache_clear()
    return _set


@pytest.fixture
def temp_db():
    """Create an empty, fully initialised SQLite database in the test's data directory."""
    db.init_db()
    return db


@pytest.fixture
def services(temp_db):
    """Services over the temporary database; the HTTP client uses the same ones."""
    return build_services(get_settings())


@pytest.fixture
def api_key(set_env):
    """Configure the server-side API key for the duration of a test."""
    set_env(API_KEY_ENV_VAR, TEST_API_KEY)
    return TEST_API_KEY


@pytest.fixture
def client(services, api_key):
    """Authenticated HTTP client for the full application backed by the temporary database."""
    return TestClient(create_app(services), headers={API_KEY_HEADER: api_key})


@pytest.fixture
def anonymous_client(temp_db, api_key):
    """HTTP client that sends no API key."""
    return TestClient(create_app())


@pytest.fixture
def run_job(client):
    """Start a background job over HTTP and return its final state."""
    def _run(path, body=None):
        response = client.post(path, json=body or {})
        assert response.status_code == 202, response.text
        job = response.json()
        deadline = time.monotonic() + 30
        while job["status"] in ("queued", "running"):
            assert time.monotonic() < deadline, f"{path} did not finish"
            time.sleep(0.01)
            job = client.get(f"/jobs/{job['id']}").json()
        return job
    return _run
