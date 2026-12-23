"""Every endpoint answers a realistic request over a populated catalogue."""
import json

import pytest
from fastapi.routing import APIRoute

from backend.config import get_settings
from backend.models.db import connection
from backend.repositories import intelligence
from ingest.tle_fetcher import save_tles
from main import create_app
from processing.timeutil import utc_now
from service.conjunction_service import conjunction_service
from service.maneuver_detection_service import maneuver_detection_service
from service.ssa_service import SSAService
from tests.tle_samples import GOES_16, ISS, ISS_EPOCH, with_elements, with_norad_id

SSO = with_elements(with_norad_id(ISS, 90001, "SSO SAT"), inclination_deg=97.8, mean_motion=14.9)
CLONE = with_norad_id(ISS, 99001, "ISS CLONE")
STATION = {"name": "Ankara", "lat": 39.9, "lon": 32.8}
MANEUVER = {"primary_norad_id": 25544, "secondary_norad_id": 99001, "tca": "2026-07-01T06:00:00Z"}

# (method, route path): (request path, JSON body, keys expected in the response or its first element)
REQUESTS = {
    ("GET", "/"): ("/", None, None),
    ("GET", "/health"): ("/health", None, {"status", "version"}),
    ("GET", "/tle/list"): ("/tle/list", None, {"items", "total"}),
    ("GET", "/tle/count"): ("/tle/count", None, {"count"}),
    ("GET", "/tle/search"): ("/tle/search?q=iss", None, {"items", "total"}),
    ("GET", "/tle/history/{norad_id}"): ("/tle/history/25544", None, {"norad_id", "epoch", "archived_at"}),
    ("GET", "/tle/{norad_id}"): ("/tle/25544", None, {"norad_id", "sat_name", "line1", "line2"}),
    ("GET", "/orbit/propagate/{norad_id}"): (
        "/orbit/propagate/25544?duration_minutes=2&step_seconds=60", None, {"lat", "lon"},
    ),
    ("POST", "/conjunctions/run-screening"): (
        "/conjunctions/run-screening", None, {"status", "processed_pairs", "alerts_saved"},
    ),
    ("GET", "/conjunctions/alerts"): ("/conjunctions/alerts?type=DOCKING", None, {"items", "total"}),
    ("POST", "/maneuver/calculate"): (
        "/maneuver/calculate", MANEUVER, {"success", "burn_time", "dv_vector_m_s", "predicted_miss_km"},
    ),
    ("POST", "/maneuver-detection/run"): ("/maneuver-detection/run", None, {"status", "new_events"}),
    ("GET", "/maneuver-detection/events"): (
        "/maneuver-detection/events?norad_id=25544", None, {"items", "total"},
    ),
    ("GET", "/ssa/results"): ("/ssa/results", None, {"items", "total"}),
    ("GET", "/ssa/regimes"): ("/ssa/regimes", None, set()),
    ("GET", "/ssa/prediction/{norad_id}"): (
        "/ssa/prediction/25544", None, {"category", "confidence", "cluster_id"},
    ),
    ("GET", "/ssa/status"): ("/ssa/status", None, {"pending", "total"}),
    ("GET", "/ssa/heatmap"): ("/ssa/heatmap", None, {"x", "y", "cluster_id"}),
    ("GET", "/ssa/performance-report"): ("/ssa/performance-report", None, {"accuracy"}),
    ("GET", "/ground-scheduling/stations"): ("/ground-scheduling/stations", None, {"id", "name"}),
    ("POST", "/ground-scheduling/stations"): ("/ground-scheduling/stations", STATION, {"id", "created_at"}),
    ("GET", "/ground-scheduling/candidate-stations"): (
        "/ground-scheduling/candidate-stations", None, {"name", "lat_deg", "lon_deg"},
    ),
    ("GET", "/ground-scheduling/scenario"): (
        "/ground-scheduling/scenario?num_satellites=1&num_stations=1&duration_hours=2", None,
        {"total_passes", "missed_passes", "capacity_loss_pct"},
    ),
    ("GET", "/ground-scheduling/scenarios"): (
        "/ground-scheduling/scenarios?satellite_counts=1&station_counts=1,2&duration_hours=2", None,
        {"num_satellites", "num_stations", "capacity_loss_pct"},
    ),
    ("POST", "/maintenance/analyze"): (
        "/maintenance/analyze", {"station_name": "Ankara", "duration_hours": 4},
        {"best_windows", "worst_windows", "satellite_weight_details"},
    ),
}
# These need the network or a trained model and are covered with stand-ins elsewhere.
STUBBED_ROUTES = {("POST", "/tle/refresh"), ("POST", "/ssa/train"), ("POST", "/ssa/run-analysis")}


@pytest.fixture
def populated_client(client, monkeypatch):
    # The shared service would keep models loaded by other tests.
    monkeypatch.setattr("backend.api.router_ssa.ssa_service", SSAService())
    monkeypatch.setattr("service.maintenance_service.utc_now", lambda: ISS_EPOCH)
    monkeypatch.setattr("service.capacity_planning_service.utc_now", lambda: ISS_EPOCH)
    monkeypatch.setattr("backend.api.router_propagate.utc_now", lambda: ISS_EPOCH)

    save_tles([with_elements(ISS, epoch=26181.5, mean_motion=15.48)])
    save_tles([ISS, CLONE, SSO, GOES_16])
    conjunction_service.run_conjunction_screening(analysis_start_time=ISS_EPOCH)
    maneuver_detection_service.detect_all_satellites()
    with connection() as conn:
        intelligence.upsert_many(conn, [{
            "norad_id": 25544, "predicted_category": "Space Science", "confidence": 0.9, "cluster_id": 1,
            "is_anomaly": 0, "predicted_country": "USA", "decay_risk": "DÜŞÜK",
            "predicted_at": utc_now().isoformat(),
        }])
    get_settings().ssa_metrics_path.write_text(json.dumps({"accuracy": 0.9}))
    client.post("/ground-scheduling/stations", json=STATION)
    return client


def _routes():
    return {
        (method, route.path)
        for route in create_app().routes if isinstance(route, APIRoute)
        for method in route.methods
    }


def test_every_route_has_a_smoke_request():
    assert _routes() == set(REQUESTS) | STUBBED_ROUTES


@pytest.mark.parametrize("route", sorted(REQUESTS), ids=" ".join)
def test_endpoint_returns_the_expected_fields(populated_client, route):
    path, body, expected = REQUESTS[route]

    response = populated_client.request(route[0], path, json=body)

    assert response.status_code == 200, response.text
    if expected is None:
        return
    payload = response.json()
    first = payload[0] if isinstance(payload, list) else payload
    assert expected <= set(first)
    if "items" in expected:
        assert payload["total"] == len(payload["items"]) > 0


def test_alerts_identify_satellites_by_norad_id(populated_client):
    (alert,) = populated_client.get("/conjunctions/alerts?type=DOCKING").json()["items"]

    assert {alert["sat1_norad_id"], alert["sat2_norad_id"]} == {25544, 99001}


def test_capacity_scenario_uses_the_reference_orbit_population(populated_client):
    query = "num_satellites=5&num_stations=1&duration_hours=24"
    result = populated_client.get(f"/ground-scheduling/scenario?{query}").json()

    assert result["actual_satellites_used"] == 1
    assert result["total_passes"] > 0
    assert (result["missed_passes"], result["additional_stations_for_target"]) == (0, 0)


def test_ssa_operations_report_their_result(client, monkeypatch):
    service = SSAService()
    monkeypatch.setattr(service, "train_model", lambda: "trained")
    monkeypatch.setattr(service, "analyze_all_satellites", lambda: 7)
    monkeypatch.setattr("backend.api.router_ssa.ssa_service", service)

    assert client.post("/ssa/train").json() == {"message": "trained"}
    assert client.post("/ssa/run-analysis").json()["processed_satellites"] == 7


@pytest.mark.parametrize("path", ["/tle/1", "/tle/history/1", "/ssa/performance-report"])
def test_missing_resources_return_404(client, path):
    assert client.get(path).status_code == 404
