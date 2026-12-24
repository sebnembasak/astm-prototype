"""Every endpoint answers a realistic request over a populated catalogue."""

from datetime import datetime, timezone

import numpy as np
import pytest
from fastapi.routing import APIRoute

from backend.config import get_settings
from backend.models.db import connection
from backend.repositories import intelligence
from ingest.tle_fetcher import save_tles
from main import create_app
from processing.propagator import propagate, tle_to_satrec
from processing.timeutil import utc_now
from service.purpose_model import PurposeModel, save_model
from tests.tle_samples import GOES_16, ISS, ISS_EPOCH, with_elements, with_norad_id

SSO = with_elements(with_norad_id(ISS, 90001, "SSO SAT"), inclination_deg=97.8, mean_motion=14.9)
CLONE = with_norad_id(ISS, 99001, "ISS CLONE")
STATION = {"name": "Ankara", "lat": 39.9, "lon": 32.8}
MANEUVER = {"primary_norad_id": 25544, "secondary_norad_id": 90001, "tca": "2026-07-01T06:00:00Z"}

# (method, route path): (request path, JSON body, keys expected in the response or its first element)
REQUESTS = {
    ("GET", "/"): ("/", None, None),
    ("GET", "/health"): ("/health", None, {"status", "version"}),
    ("GET", "/jobs"): ("/jobs", None, None),
    ("GET", "/tle/list"): ("/tle/list", None, {"items", "total"}),
    ("GET", "/tle/count"): ("/tle/count", None, {"count"}),
    ("GET", "/tle/search"): ("/tle/search?q=iss", None, {"items", "total"}),
    ("GET", "/tle/history/{norad_id}"): ("/tle/history/25544", None, {"norad_id", "epoch", "archived_at"}),
    ("GET", "/tle/{norad_id}"): ("/tle/25544", None, {"norad_id", "sat_name", "line1", "line2"}),
    ("GET", "/orbit/propagate/{norad_id}"): (
        "/orbit/propagate/25544?duration_minutes=2&step_seconds=60", None, {"lat", "lon"},
    ),
    ("GET", "/orbit/current/{norad_id}"): ("/orbit/current/25544", None, {"time", "is_current", "orbit_km"}),
    ("GET", "/orbit/states"): ("/orbit/states?time=2026-07-01T06:00:00Z", None, None),
    ("GET", "/conjunctions/alerts/{alert_id}/encounter"): (
        "/conjunctions/alerts/1/encounter", None, {"miss_sigma_km", "objects"},
    ),
    ("GET", "/conjunctions/alerts"): ("/conjunctions/alerts?type=DOCKING", None, {"items", "total"}),
    ("GET", "/conjunctions/alerts/{alert_id}/cdm"): ("/conjunctions/alerts/1/cdm", None, None),
    ("POST", "/maneuver/calculate"): (
        "/maneuver/calculate", MANEUVER, {"success", "burn_time", "dv_rtn_m_s", "probability_after"},
    ),
    ("GET", "/maneuver-detection/events"): (
        "/maneuver-detection/events?norad_id=25544", None, {"items", "total"},
    ),
    ("GET", "/ssa/results"): ("/ssa/results?q=25544&regime=LEO&purpose=Space Science", None, {"items", "total"}),
    ("GET", "/ssa/prediction/{norad_id}"): (
        "/ssa/prediction/25544", None, {"category", "category_source", "regime"},
    ),
    ("GET", "/ssa/status"): ("/ssa/status", None, {"pending", "total", "purposes", "anomalies"}),
    ("GET", "/ssa/heatmap"): ("/ssa/heatmap", None, {"x", "y", "regime"}),
    ("GET", "/ssa/performance-report"): ("/ssa/performance-report", None, {"accuracy"}),
    ("GET", "/maneuver-detection/events/{event_id}/altitude"): (
        "/maneuver-detection/events/1/altitude", None, {"measured", "predicted"},
    ),
    ("GET", "/ground-scheduling/stations"): ("/ground-scheduling/stations", None, {"id", "name"}),
    ("POST", "/ground-scheduling/stations"): ("/ground-scheduling/stations", STATION, {"id", "created_at"}),
    ("GET", "/ground-scheduling/candidate-stations"): (
        "/ground-scheduling/candidate-stations", None, {"name", "lat_deg", "lon_deg"},
    ),
}
# Path of a background operation: (JSON body, keys expected in the job result or its first element)
JOB_REQUESTS = {
    "/conjunctions/run-screening": ({}, {"screened_objects", "stale_objects", "alerts_saved"}),
    "/maneuver-detection/run": ({}, {"new_events"}),
    "/ground-scheduling/scenario": (
        {"num_satellites": 1, "num_stations": 1, "duration_hours": 2},
        {"total_passes", "demand_minutes", "unmet_pct"},
    ),
    "/ground-scheduling/scenarios": (
        {"satellite_counts": [1], "station_counts": [1, 2], "duration_hours": 2},
        {"num_satellites", "num_stations", "unmet_pct"},
    ),
    "/maintenance/analyze": (
        {"station_name": "Ankara", "duration_hours": 4},
        {"best_windows", "worst_windows", "window_costs", "satellite_weight_details"},
    ),
}
# These need the network or a trained model and are covered with stand-ins elsewhere.
STUBBED_ROUTES = {("POST", "/tle/refresh"), ("POST", "/ssa/train"), ("POST", "/ssa/run-analysis")}


@pytest.fixture
def populated_client(client, services, monkeypatch):
    monkeypatch.setattr("service.conjunction_service.utc_now", lambda: ISS_EPOCH)
    monkeypatch.setattr("service.maintenance_service.utc_now", lambda: ISS_EPOCH)
    monkeypatch.setattr("service.capacity_planning_service.utc_now", lambda: ISS_EPOCH)
    monkeypatch.setattr("backend.api.router_propagate.utc_now", lambda: ISS_EPOCH)
    monkeypatch.setattr("service.maneuver_service.utc_now", lambda: ISS_EPOCH)

    save_tles([with_elements(ISS, epoch=26181.5, mean_motion=15.48)])
    save_tles([ISS, CLONE, SSO, GOES_16])
    services.conjunction.run_conjunction_screening(analysis_start_time=ISS_EPOCH)
    services.maneuver_detection.detect_all_satellites()
    with connection() as conn:
        intelligence.upsert_many(conn, [{
            "norad_id": 25544, "category": "Space Science", "category_source": "MODEL", "confidence": 0.9,
            "country": "USA", "regime": "LEO", "is_anomaly": 0, "decay_risk": "DÜŞÜK",
            "predicted_at": utc_now().isoformat(),
        }])
    save_model(PurposeModel(None, {"accuracy": 0.9}), get_settings().ssa_model_path)
    client.post("/ground-scheduling/stations", json=STATION)
    return client


def _routes():
    return {
        (method, route.path)
        for route in create_app().routes if isinstance(route, APIRoute)
        for method in route.methods
    }


def test_every_route_has_a_smoke_request():
    job_routes = {("POST", path) for path in JOB_REQUESTS} | {("GET", "/jobs/{job_id}")}
    assert _routes() == set(REQUESTS) | job_routes | STUBBED_ROUTES


def test_every_endpoint_returns_the_expected_fields(populated_client):
    for (method, _), (path, body, expected) in REQUESTS.items():
        response = populated_client.request(method, path, json=body)

        assert response.status_code == 200, (path, response.text)
        if expected is None:
            continue
        payload = response.json()
        first = payload[0] if isinstance(payload, list) else payload
        assert expected <= set(first), path
        if "items" in expected:
            assert payload["total"] == len(payload["items"]) > 0, path


@pytest.mark.parametrize("change", [
    {"tca": "2026-07-01T06:10:00+03:00"},  # Ten minutes after the current time.
    {"secondary_norad_id": 99001},  # Flies together with the primary.
])
def test_impossible_maneuver_returns_422(populated_client, change):
    response = populated_client.post("/maneuver/calculate", json=MANEUVER | change)

    assert response.status_code == 422, response.text


def test_every_background_operation_returns_its_result(populated_client, run_job):
    for path, (body, expected) in JOB_REQUESTS.items():
        job = run_job(path, body)

        assert job["status"] == "succeeded", (path, job["error"])
        result = job["result"]
        assert expected <= set(result[0] if isinstance(result, list) else result), path


def test_catalogue_states_match_the_propagator(populated_client):
    response = populated_client.get("/orbit/states", params={"time": "2026-07-01T06:00:00Z"})

    states = np.frombuffer(response.content, "<f4").reshape(-1, 9)
    (iss,) = states[states[:, 0] == 25544]
    r_km, v_km_s = propagate(tle_to_satrec(*ISS[1:]), datetime(2026, 7, 1, 6, tzinfo=timezone.utc))
    assert iss[2:] == pytest.approx([*r_km, *v_km_s, 0], rel=1e-6)


def test_searches_accept_a_norad_id(populated_client):
    for path in ("/tle/search?q=25544", "/conjunctions/alerts?type=DOCKING&q=25544"):
        assert populated_client.get(path).json()["total"] == 1, path
    assert populated_client.get("/conjunctions/alerts?type=DOCKING&q=90001").json()["total"] == 0


def test_alerts_identify_satellites_by_norad_id(populated_client):
    (alert,) = populated_client.get("/conjunctions/alerts?type=DOCKING").json()["items"]

    assert {alert["sat1_norad_id"], alert["sat2_norad_id"]} == {25544, 99001}
