from datetime import datetime, timedelta, timezone

import pytest

from processing.ground_station import PassWindow
from service.capacity_planning_service import CapacityPlanningService
from service.tle_service import TleService

EPOCH = datetime(2026, 1, 1, tzinfo=timezone.utc)
SATELLITES = [(1, "SAT-1", None), (2, "SAT-2", None)]
# Seconds each candidate sees satellite 2; the first one is already in use.
CANDIDATE_CONTACT_S = {"Base": 0, "Worse": 0, "Small": 40, "Big": 80}


def make_window(sat_id, station_name, duration_s):
    return PassWindow(
        sat_id=sat_id, sat_name=f"SAT-{sat_id}", station_name=station_name,
        aos=EPOCH, los=EPOCH + timedelta(seconds=duration_s), max_elevation_deg=45.0,
    )


@pytest.mark.parametrize("reduction_pct, expected_count", [(50.0, 1), (99.0, None)])
def test_most_useful_station_is_added_first(monkeypatch, reduction_pct, expected_count):
    monkeypatch.setattr(
        "service.capacity_planning_service.CANDIDATE_GROUND_STATIONS",
        [{"name": name, "lat_deg": 0.0, "lon_deg": 0.0} for name in CANDIDATE_CONTACT_S],
    )
    monkeypatch.setattr(
        "service.capacity_planning_service.compute_all_pass_windows",
        lambda satellites, stations, start, end: [
            make_window(2, stations[0].name, CANDIDATE_CONTACT_S[stations[0].name])
        ],
    )

    # The base station can only serve one of the two satellites.
    count, path = CapacityPlanningService(TleService())._stations_needed_for_target(
        SATELLITES, 1, [make_window(1, "Base", 100), make_window(2, "Base", 100)], 100,
        EPOCH, EPOCH + timedelta(days=1), reduction_pct,
    )

    assert count == expected_count
    assert path[0] == "Big"
    assert "Base" not in path
