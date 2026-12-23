import pytest

from ingest.tle_fetcher import GroupResult, GroupStatus, IngestReport, TleIngestError, save_tles
from service.tle_service import tle_service
from tests.tle_samples import GOES_16, ISS, with_norad_id

PAGED_ENDPOINTS = (
    "/tle/list",
    "/tle/search?q=ISS",
    "/conjunctions/alerts",
    "/maneuver-detection/events",
    "/ssa/results",
)


@pytest.mark.parametrize("endpoint", PAGED_ENDPOINTS)
@pytest.mark.parametrize("query", ["page=0", "page=-1", "limit=0", "limit=-1", "limit=501", "page=abc"])
def test_paged_endpoints_reject_invalid_paging(client, endpoint, query):
    separator = "&" if "?" in endpoint else "?"
    assert client.get(f"{endpoint}{separator}{query}").status_code == 422


@pytest.mark.parametrize("endpoint", PAGED_ENDPOINTS)
def test_paged_endpoints_return_page_envelope(client, endpoint):
    body = client.get(endpoint).json()
    assert body == {"items": [], "total": 0, "page": 1, "limit": 50, "pages": 0}


def test_tle_list_pages_through_catalogue(client):
    save_tles([ISS, GOES_16, with_norad_id(ISS, 99001, "ISS CLONE")])

    first = client.get("/tle/list?limit=2&page=1").json()
    second = client.get("/tle/list?limit=2&page=2").json()

    assert (first["total"], first["pages"], len(first["items"])) == (3, 2, 2)
    assert [s["sat_name"] for s in first["items"] + second["items"]] == ["GOES 16", "ISS (ZARYA)", "ISS CLONE"]


def test_tle_search_treats_like_wildcards_literally(client):
    save_tles([ISS, GOES_16])

    assert client.get("/tle/search?q=%25%25").json()["total"] == 0
    assert client.get("/tle/search?q=iss").json()["total"] == 1


def test_conjunction_alerts_reject_unknown_event_type(client):
    assert client.get("/conjunctions/alerts?type=COLLISION,BOGUS").status_code == 422
    assert client.get("/conjunctions/alerts?type=").status_code == 422
    assert client.get("/conjunctions/alerts?type=formation,GEO_NEIGHBOR").status_code == 200


def test_maneuver_events_for_unknown_satellite_is_404(client):
    assert client.get("/maneuver-detection/events?norad_id=12345").status_code == 404


def test_ssa_prediction_for_unknown_satellite_is_404(client):
    assert client.get("/ssa/prediction/12345").status_code == 404


@pytest.mark.parametrize("query", [
    "step_seconds=0",
    "step_seconds=-60",
    "step_seconds=3601",
    "duration_minutes=0",
    "duration_minutes=1441",
    "duration_minutes=1440&step_seconds=1",
])
def test_orbit_propagation_rejects_unbounded_requests(client, query):
    assert client.get(f"/orbit/propagate/1?{query}").status_code == 422


def test_orbit_propagation_accepts_dashboard_request(client):
    save_tles([ISS])
    norad_id = client.get("/tle/list").json()["items"][0]["norad_id"]
    assert norad_id == 25544

    response = client.get(f"/orbit/propagate/{norad_id}?duration_minutes=100&step_seconds=10")

    assert response.status_code == 200
    assert len(response.json()) == 601


@pytest.mark.parametrize("query", [
    "num_satellites=0&num_stations=1",
    "num_satellites=201&num_stations=1",
    "num_satellites=10&num_stations=14",
    "num_satellites=10&num_stations=1&duration_hours=73",
])
def test_ground_scenario_rejects_out_of_range_parameters(client, query):
    assert client.get(f"/ground-scheduling/scenario?{query}").status_code == 422


@pytest.mark.parametrize("query", [
    "satellite_counts=a,b",
    "satellite_counts=0",
    "station_counts=99",
    "satellite_counts=1,2,3,4,5,6,7&station_counts=1,2,3",
])
def test_ground_scenario_grid_rejects_invalid_lists(client, query):
    assert client.get(f"/ground-scheduling/scenarios?{query}").status_code == 422


@pytest.mark.parametrize("payload", [
    {"name": "", "lat": 0, "lon": 0},
    {"name": "X", "lat": 91, "lon": 0},
    {"name": "X", "lat": 0, "lon": -181},
    {"name": "X", "lat": 0, "lon": 0, "min_elevation_deg": 90},
])
def test_ground_station_creation_validates_coordinates(client, payload):
    assert client.post("/ground-scheduling/stations", json=payload).status_code == 422


@pytest.mark.parametrize("target", [0, -1, 101])
def test_maneuver_rejects_out_of_range_target_distance(client, target):
    payload = {"primary_norad_id": 1, "secondary_norad_id": 2, "tca": "2026-07-01T03:00:00Z", "target_miss_km": target}
    assert client.post("/maneuver/calculate", json=payload).status_code == 422


def _report(*groups):
    return IngestReport([GroupResult(name, status, stored=stored) for name, status, stored in groups])


def test_tle_refresh_reports_each_group(client, monkeypatch):
    report = _report(("stations", GroupStatus.FETCHED, 12), ("debris", GroupStatus.FAILED, 0))
    monkeypatch.setattr(tle_service, "update_tles_from_source", lambda: report)

    body = client.post("/tle/refresh").json()

    assert body["count"] == 12
    assert "debris" in body["message"]
    assert [(g["group"], g["status"]) for g in body["groups"]] == [("stations", "fetched"), ("debris", "failed")]


def test_tle_refresh_returns_bad_gateway_when_every_group_fails(client, monkeypatch):
    report = _report(("stations", GroupStatus.FAILED, 0))

    def fail():
        raise TleIngestError(report)

    monkeypatch.setattr(tle_service, "update_tles_from_source", fail)

    assert client.post("/tle/refresh").status_code == 502
