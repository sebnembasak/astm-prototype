from ingest.tle_fetcher import GroupResult, GroupStatus, IngestReport, save_tles
from service.tle_service import tle_service
from tests.tle_samples import GOES_16, ISS, with_norad_id

PAGED_ENDPOINTS = (
    "/tle/list?",
    "/tle/search?q=ISS&",
    "/conjunctions/alerts?",
    "/maneuver-detection/events?",
    "/ssa/results?",
)


def test_out_of_range_requests_are_rejected(client):
    maneuver = {"primary_norad_id": 1, "secondary_norad_id": 2, "tca": "2026-07-01T03:00:00Z", "target_miss_km": 0}
    requests = [
        *(("GET", f"{endpoint}{query}", None) for endpoint in PAGED_ENDPOINTS for query in ("page=0", "limit=501")),
        ("GET", "/conjunctions/alerts?type=BOGUS", None),
        ("GET", "/orbit/propagate/1?step_seconds=0", None),
        ("GET", "/orbit/propagate/1?duration_minutes=1440&step_seconds=1", None),
        ("POST", "/ground-scheduling/scenario", {"num_satellites": 201, "num_stations": 1}),
        ("POST", "/ground-scheduling/scenarios", {"satellite_counts": [1] * 7, "station_counts": [1, 2, 3]}),
        ("POST", "/ground-scheduling/stations", {"name": "X", "lat": 91, "lon": 0}),
        ("POST", "/maneuver/calculate", maneuver),
    ]

    accepted = [path for method, path, body in requests if client.request(method, path, json=body).status_code != 422]

    assert accepted == []


def test_tle_list_pages_through_catalogue(client):
    save_tles([ISS, GOES_16, with_norad_id(ISS, 99001, "ISS CLONE")])

    first = client.get("/tle/list?limit=2&page=1").json()
    second = client.get("/tle/list?limit=2&page=2").json()

    assert (first["total"], first["pages"], len(first["items"])) == (3, 2, 2)
    assert [s["sat_name"] for s in first["items"] + second["items"]] == ["GOES 16", "ISS (ZARYA)", "ISS CLONE"]


def _report(*groups):
    return IngestReport([GroupResult(name, status, stored=stored) for name, status, stored in groups])


def test_tle_refresh_reports_each_group(run_job, monkeypatch):
    report = _report(("stations", GroupStatus.FETCHED, 12), ("debris", GroupStatus.FAILED, 0))
    monkeypatch.setattr(tle_service, "update_tles_from_source", lambda: report)

    result = run_job("/tle/refresh")["result"]

    assert result["count"] == 12
    assert "debris" in result["message"]
    assert [(g["group"], g["status"]) for g in result["groups"]] == [("stations", "fetched"), ("debris", "failed")]
