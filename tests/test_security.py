import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from backend.api.security import API_KEY_ENV_VAR, API_KEY_HEADER, require_api_key
from main import DEFAULT_ALLOWED_ORIGINS, create_app

PROTECTED_ROUTES = {
    ("POST", "/tle/refresh"),
    ("POST", "/conjunctions/run-screening"),
    ("POST", "/ssa/train"),
    ("POST", "/ssa/run-analysis"),
    ("POST", "/maneuver-detection/run"),
    ("POST", "/ground-scheduling/stations"),
    ("GET", "/ground-scheduling/scenario"),
    ("GET", "/ground-scheduling/scenarios"),
    ("POST", "/maintenance/analyze"),
}

STATION = {"name": "Ankara", "lat": 39.9, "lon": 32.8}


def _protected_routes():
    return {
        (method, route.path)
        for route in create_app().routes
        if isinstance(route, APIRoute)
        and any(dep.call is require_api_key for dep in route.dependant.dependencies)
        for method in route.methods
    }


def test_exactly_the_mutating_and_heavy_routes_are_protected():
    assert _protected_routes() == PROTECTED_ROUTES


@pytest.mark.parametrize("method, path", sorted(PROTECTED_ROUTES))
def test_protected_routes_reject_missing_key(anonymous_client, method, path):
    response = anonymous_client.request(method, path)

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == API_KEY_HEADER


def test_wrong_key_is_rejected(anonymous_client):
    response = anonymous_client.post(
        "/ground-scheduling/stations", json=STATION, headers={API_KEY_HEADER: "wrong"}
    )
    assert response.status_code == 401


def test_valid_key_is_accepted(client):
    response = client.post("/ground-scheduling/stations", json=STATION)

    assert response.status_code == 200
    assert response.json()["name"] == "Ankara"


def test_authentication_precedes_input_validation(anonymous_client):
    assert anonymous_client.get("/ground-scheduling/scenario?num_satellites=0").status_code == 401


@pytest.mark.parametrize("value", [None, "", "   "])
def test_protected_routes_are_disabled_without_configured_key(temp_db, monkeypatch, value):
    if value is None:
        monkeypatch.delenv(API_KEY_ENV_VAR, raising=False)
    else:
        monkeypatch.setenv(API_KEY_ENV_VAR, value)
    client = TestClient(create_app(), headers={API_KEY_HEADER: "anything"})

    response = client.post("/ground-scheduling/stations", json=STATION)

    assert response.status_code == 503
    assert API_KEY_ENV_VAR in response.json()["detail"]


def test_read_only_routes_stay_public(anonymous_client):
    assert anonymous_client.get("/tle/count").status_code == 200
    assert anonymous_client.get("/ground-scheduling/stations").status_code == 200


def test_cors_allows_api_key_header(anonymous_client):
    response = anonymous_client.options(
        "/tle/refresh",
        headers={
            "Origin": DEFAULT_ALLOWED_ORIGINS[0],
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": API_KEY_HEADER,
        },
    )

    assert response.status_code == 200
    assert API_KEY_HEADER.lower() in response.headers["access-control-allow-headers"].lower()
