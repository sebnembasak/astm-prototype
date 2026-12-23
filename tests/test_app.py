import inspect
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from backend import __version__
from backend.config import DEFAULT_ALLOWED_ORIGINS, get_settings
from main import create_app
from service.conjunction_service import conjunction_service

NON_BLOCKING_ENDPOINTS = {"/health"}


def _preflight(client: TestClient, origin: str, method: str = "POST"):
    return client.options(
        "/conjunctions/run-screening",
        headers={"Origin": origin, "Access-Control-Request-Method": method},
    )


def test_route_handlers_run_in_threadpool():
    coroutine_routes = [
        route.path for route in create_app().routes
        if isinstance(route, APIRoute)
        and route.path not in NON_BLOCKING_ENDPOINTS
        and inspect.iscoroutinefunction(route.endpoint)
    ]
    assert coroutine_routes == []


def test_long_running_request_does_not_block_other_requests(client, monkeypatch):
    started, release = threading.Event(), threading.Event()

    def slow_screening():
        started.set()
        release.wait(timeout=5)
        return {"status": "completed", "processed_pairs": 0, "alerts_saved": 0}

    monkeypatch.setattr(conjunction_service, "run_conjunction_screening", slow_screening)

    with client, ThreadPoolExecutor(max_workers=1) as pool:
        slow = pool.submit(client.post, "/conjunctions/run-screening")
        assert started.wait(timeout=5)

        assert client.get("/tle/count").status_code == 200
        assert not slow.done()

        release.set()
        assert slow.result(timeout=5).status_code == 200


@pytest.mark.parametrize("origin", DEFAULT_ALLOWED_ORIGINS)
def test_cors_allows_local_dashboard_origins_by_default(client, origin):
    response = _preflight(client, origin)

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == origin
    assert "access-control-allow-credentials" not in response.headers


def test_cors_rejects_unknown_origin(client):
    response = _preflight(client, "https://attacker.example")

    assert response.status_code == 400
    assert "access-control-allow-origin" not in response.headers


def test_cors_rejects_unlisted_method(client):
    assert _preflight(client, DEFAULT_ALLOWED_ORIGINS[0], method="DELETE").status_code == 400


def test_cors_origins_are_configurable(temp_db, set_env):
    set_env("ASTM_ALLOWED_ORIGINS", "https://ops.example.com, https://astm.example.com")
    client = TestClient(create_app())

    assert _preflight(client, "https://astm.example.com").status_code == 200
    assert _preflight(client, DEFAULT_ALLOWED_ORIGINS[0]).status_code == 400


def test_database_is_initialised_on_startup(tmp_path, set_env):
    set_env("ASTM_DATA_DIR", str(tmp_path / "fresh" / "data"))
    db_path = get_settings().db_path
    assert not db_path.exists()

    with TestClient(create_app()) as client:
        assert db_path.exists()
        assert client.get("/tle/count").json() == {"count": 0}


def test_dashboard_and_health_are_served(client):
    assert client.get("/").headers["content-type"].startswith("text/html")
    health = client.get("/health").json()
    assert (health["status"], health["version"]) == ("OK", __version__)
