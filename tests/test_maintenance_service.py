import math
from datetime import timedelta

import pytest

from ingest.tle_fetcher import save_tles
from processing.ground_station import PassWindow
from processing.timeutil import parse_utc
from service import maintenance_service as maintenance
from service.maintenance_service import MaintenanceService
from tests.tle_samples import GOES_16, ISS, ISS_EPOCH, with_elements, with_norad_id

SSO = with_elements(with_norad_id(ISS, 90001, "SSO SAT"), inclination_deg=97.8, mean_motion=14.9)


@pytest.fixture
def service(temp_db, monkeypatch):
    monkeypatch.setattr(maintenance, "utc_now", lambda: ISS_EPOCH)
    return MaintenanceService()


def _pass(start_min, end_min, sat_id=1):
    return PassWindow(
        sat_id=sat_id, sat_name=f"SAT-{sat_id}", station_name="Ankara",
        aos=ISS_EPOCH + timedelta(minutes=start_min), los=ISS_EPOCH + timedelta(minutes=end_min),
        max_elevation_deg=45.0,
    )


def test_lifetime_is_one_year_at_the_calibration_point():
    assert maintenance._estimate_lifetime_days(1e-4, 400) == pytest.approx(365)
    assert maintenance._estimate_lifetime_days(2e-4, 400) == pytest.approx(182.5)


def test_lifetime_grows_with_altitude():
    lifetimes = [maintenance._estimate_lifetime_days(1e-4, altitude) for altitude in range(200, 1100, 50)]

    assert lifetimes == sorted(lifetimes)
    assert lifetimes[0] < 30 < 3650 < lifetimes[-1]


@pytest.mark.parametrize("bstar, altitude_km", [(0, 400), (-1e-4, 400), (1e-4, 35786), (1e-4, -1)])
def test_lifetime_is_unbounded_without_measurable_drag(bstar, altitude_km):
    assert maintenance._estimate_lifetime_days(bstar, altitude_km) == math.inf


@pytest.mark.parametrize("days, weight", [(179, 3.0), (180, 2.0), (364, 2.0), (365, 1.0), (math.inf, 1.0)])
def test_short_lived_satellites_weigh_more(days, weight):
    assert maintenance._weight_from_lifetime(days) == weight


def _store_history(bstars):
    for day, bstar in enumerate(bstars):
        save_tles([with_elements(ISS, epoch=26178.0 + day, bstar=bstar)])


def test_bstar_trend_is_projected_to_the_analysis_time(temp_db):
    _store_history(["10000-3", "11000-3", "12000-3", "50000-3"])

    # The current TLE is not part of the history, so the trend is +1e-5 per day.
    bstar, points, source = maintenance._bstar_regression(25544, parse_utc("2026-06-30T00:00:00+00:00"))

    assert (points, source) == (3, "regression")
    assert bstar == pytest.approx(1.3e-4, rel=1e-3)


def test_bstar_projection_is_bounded(temp_db):
    _store_history(["10000-3", "11000-3", "12000-3", "50000-3"])

    bstar, _, _ = maintenance._bstar_regression(25544, parse_utc("2027-06-30T00:00:00+00:00"))

    assert bstar == pytest.approx(2 * 1.1e-4, rel=1e-3)


@pytest.mark.parametrize("bstars, points", [
    (["10000-3"], 0),
    (["10000-3", "11000-3", "12000-3"], 2),
    (["10000-3", "-11000-3", "12000-3", "13000-3"], 2),
])
def test_short_bstar_history_falls_back_to_the_snapshot(temp_db, bstars, points):
    _store_history(bstars)

    assert maintenance._bstar_regression(25544, ISS_EPOCH) == (None, points, "snapshot")


def test_window_cost_is_weighted_contact_time():
    passes = [_pass(0, 10, sat_id=1), _pass(20, 25, sat_id=2), _pass(60, 70, sat_id=1)]

    cost, lost = MaintenanceService()._score_window(
        ISS_EPOCH + timedelta(minutes=5), ISS_EPOCH + timedelta(minutes=60), passes, {1: 3.0},
    )

    assert [p.sat_norad_id for p in lost] == [1, 2]
    assert cost == 600 * 3.0 + 300 * 1.0


def test_analysis_ranks_windows_by_cost(service):
    save_tles([ISS, SSO])

    result = service.analyze("ankara", duration_hours=4, priority_norad_ids=[25544])

    assert result.station_name == "Ankara"
    assert {d.norad_id for d in result.satellite_weight_details} == {25544, 90001}
    assert result.candidate_windows_evaluated == (7 * 24 - 4) * 2 + 1
    assert result.total_passes_in_period > 20
    best, worst = result.best_windows, result.worst_windows
    assert [w.rank for w in best] == [w.rank for w in worst] == [1, 2, 3]
    assert best[0].cost_score <= best[1].cost_score <= best[2].cost_score
    assert worst[0].cost_score >= worst[1].cost_score >= worst[2].cost_score
    assert best[0].cost_score < worst[0].cost_score
    assert worst[0].passes_lost == len(worst[0].passes_lost_detail) > 0


def test_priority_satellites_are_included_outside_the_orbit_profile(service):
    save_tles([SSO, GOES_16])

    def loaded(priority, limit=30):
        return [norad_id for norad_id, _, _ in service._load_satellites(priority, limit)]

    assert loaded([]) == [90001]
    assert sorted(loaded([41866, 90001])) == [41866, 90001]
    assert loaded([41866], limit=1) == [41866]


def test_registered_station_takes_precedence_over_candidates(service, client):
    station = {"name": "Ankara", "lat": 10.0, "lon": 20.0, "min_elevation_deg": 5.0}
    assert client.post("/ground-scheduling/stations", json=station).status_code == 200

    resolved = service._resolve_station("Ankara")

    assert (resolved.lat_deg, resolved.lon_deg, resolved.min_elevation_deg) == (10.0, 20.0, 5.0)
