import inspect

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from backend.config import DEFAULT_ALLOWED_ORIGINS, get_settings
from main import create_app


def _preflight(client: TestClient, origin: str, method: str = "POST"):
    return client.options(
        "/conjunctions/run-screening",
        headers={"Origin": origin, "Access-Control-Request-Method": method},
    )


def test_route_handlers_run_in_threadpool():
    coroutine_routes = [
        route.path for route in create_app().routes
        if isinstance(route, APIRoute)
        and inspect.iscoroutinefunction(route.endpoint)
    ]
    assert coroutine_routes == []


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


def test_database_is_initialised_on_startup(tmp_path, set_env):
    set_env("ASTM_DATA_DIR", str(tmp_path / "fresh" / "data"))
    db_path = get_settings().db_path
    assert not db_path.exists()

    with TestClient(create_app()) as client:
        assert db_path.exists()
        assert client.get("/tle/count").json() == {"count": 0}


def test_health_reports_an_unusable_database(client):
    assert client.get("/health").json()["status"] == "OK"
    get_settings().db_path.write_bytes(b"not a database")

    response = client.get("/health")

    assert (response.status_code, response.json()["database"]) == (503, "UNAVAILABLE")
