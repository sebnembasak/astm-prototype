import math

import pytest

from ingest.gp_csv import tle_epoch
from processing.orbital_lifetime import estimate_lifetime_days, project_bstar
from processing.timeutil import parse_utc
from tests.tle_samples import ISS, ISS_EPOCH, with_elements


def test_lifetime_is_one_year_at_the_calibration_point():
    assert estimate_lifetime_days(1e-4, 400) == pytest.approx(365)
    assert estimate_lifetime_days(2e-4, 400) == pytest.approx(182.5)


def test_lifetime_grows_with_altitude():
    lifetimes = [estimate_lifetime_days(1e-4, altitude) for altitude in range(200, 1100, 50)]

    assert lifetimes == sorted(lifetimes)
    assert lifetimes[0] < 30 < 3650 < lifetimes[-1]


@pytest.mark.parametrize("bstar, altitude_km", [(0, 400), (1e-4, 35786)])
def test_lifetime_is_unbounded_without_measurable_drag(bstar, altitude_km):
    assert estimate_lifetime_days(bstar, altitude_km) == math.inf


def _history(bstars):
    entries = [with_elements(ISS, epoch=26178.0 + day, bstar=bstar) for day, bstar in enumerate(bstars)]
    return [
        {"norad_id": 25544, "line1": line1, "line2": line2, "epoch": tle_epoch(line1).isoformat()}
        for _, line1, line2 in entries
    ]


def test_bstar_trend_is_projected_to_the_analysis_time():
    history = _history(["10000-3", "11000-3", "12000-3"])  # The trend is +1e-5 per day.

    bstar, points, source = project_bstar(history, parse_utc("2026-06-30T00:00:00+00:00"))

    assert (points, source) == (3, "regression")
    assert bstar == pytest.approx(1.3e-4, rel=1e-3)


def test_bstar_projection_is_bounded():
    history = _history(["10000-3", "11000-3", "12000-3"])

    bstar, _, _ = project_bstar(history, parse_utc("2027-06-30T00:00:00+00:00"))

    assert bstar == pytest.approx(2 * 1.1e-4, rel=1e-3)


def test_short_bstar_history_falls_back_to_the_snapshot():
    assert project_bstar(_history(["10000-3", "11000-3"]), ISS_EPOCH) == (None, 2, "snapshot")
