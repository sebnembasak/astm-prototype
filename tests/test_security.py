import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from backend.api.security import API_KEY_HEADER, require_api_key, require_job_access
from main import create_app

PROTECTED_ROUTES = {
    ("POST", "/tle/refresh"),
    ("POST", "/conjunctions/run-screening"),
    ("POST", "/ssa/train"),
    ("POST", "/ssa/run-analysis"),
    ("POST", "/maneuver-detection/run"),
    ("POST", "/ground-scheduling/stations"),
    ("POST", "/ground-scheduling/scenario"),
    ("POST", "/ground-scheduling/scenarios"),
    ("GET", "/jobs"),
    ("GET", "/jobs/{job_id}"),
    ("POST", "/maintenance/analyze"),
}

STATION = {"name": "Ankara", "lat": 39.9, "lon": 32.8}


def _protected_routes():
    return {
        (method, route.path)
        for route in create_app().routes
        if isinstance(route, APIRoute)
        and any(dep.call in (require_api_key, require_job_access) for dep in route.dependant.dependencies)
        for method in route.methods
    }


def test_exactly_the_mutating_and_heavy_routes_are_protected():
    assert _protected_routes() == PROTECTED_ROUTES


def test_protected_routes_reject_missing_key(anonymous_client):
    statuses = {route: anonymous_client.request(*route).status_code for route in PROTECTED_ROUTES}

    assert statuses == dict.fromkeys(PROTECTED_ROUTES, 401)


def test_wrong_key_is_rejected(anonymous_client):
    response = anonymous_client.post(
        "/ground-scheduling/stations", json=STATION, headers={API_KEY_HEADER: "wrong"}
    )
    assert response.status_code == 401


def test_valid_key_is_accepted(client):
    response = client.post("/ground-scheduling/stations", json=STATION)

    assert response.status_code == 200
    assert response.json()["name"] == "Ankara"


@pytest.mark.parametrize(("host", "origin", "status"), [
    ("http://localhost:9000", None, 200),
    ("http://localhost:9000", "http://localhost:9000", 200),
    ("http://localhost:9000", "https://other-site.example", 403),
    ("http://astm.example", "http://astm.example", 403),
])
def test_without_a_configured_key_only_the_local_computer_is_served(temp_db, host, origin, status):
    client = TestClient(create_app(), base_url=host, headers={"Origin": origin} if origin else {})

    assert client.post("/ground-scheduling/stations", json=STATION).status_code == status


def test_visitors_of_a_public_demo_start_computations_but_change_no_data(anonymous_client, set_env):
    set_env("ASTM_PUBLIC_DEMO", "true")

    assert anonymous_client.get("/jobs").status_code == 200
    assert anonymous_client.post("/tle/refresh").status_code == 409
    assert anonymous_client.post("/ground-scheduling/stations", json=STATION).status_code == 401
