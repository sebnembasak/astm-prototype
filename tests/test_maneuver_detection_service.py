import pytest

from ingest.tle_fetcher import save_tles
from processing.maneuver_detection import detect_maneuver
from service.maneuver_detection_service import maneuver_detection_service
from tests.tle_samples import GOES_16, ISS, with_elements

ISS_INCLINATION, ISS_MEAN_MOTION = 51.6311, 15.49499881
BEFORE = with_elements(ISS, epoch=26180.5)
RAISED = with_elements(ISS, epoch=26181.5, mean_motion=15.48)
TILTED = with_elements(ISS, epoch=26181.5, inclination_deg=ISS_INCLINATION + 0.05)


def _as_row(tle, epoch):
    return {"line1": tle[1], "line2": tle[2], "epoch": epoch}


def _detect(before, after):
    return detect_maneuver(
        _as_row(before, "2026-06-29T12:00:00+00:00"), _as_row(after, "2026-06-30T12:00:00+00:00"),
    )


def test_orbit_raise_is_stored_with_its_delta_v(temp_db):
    save_tles([BEFORE])
    save_tles([RAISED, GOES_16])

    assert maneuver_detection_service.detect_all_satellites() == 1

    (event,), total = maneuver_detection_service.get_maneuver_events(10, 0)
    assert total == 1
    assert (event["norad_id"], event["sat_name"]) == (25544, ISS[0])
    assert event["maneuver_type"] == "ALTITUDE_CHANGE"
    assert event["dt_hours"] == pytest.approx(24)
    # Circular orbit: dv = v / 3 * dn / n with v = 7.66 km/s.
    expected_dv = 7660 / 3 * (ISS_MEAN_MOTION - 15.48) / ISS_MEAN_MOTION
    assert event["estimated_dv_m_s"] == pytest.approx(expected_dv, rel=0.01)


def test_repeated_scan_adds_no_duplicates(temp_db):
    save_tles([BEFORE])
    save_tles([RAISED])

    assert maneuver_detection_service.detect_all_satellites() == 1
    assert maneuver_detection_service.detect_all_satellites() == 0
    assert maneuver_detection_service.get_maneuver_events(10, 0)[1] == 1


def test_every_consecutive_pair_is_compared(temp_db):
    for tle in (BEFORE, RAISED, with_elements(RAISED, epoch=26182.5), with_elements(ISS, epoch=26183.5)):
        save_tles([tle])

    assert maneuver_detection_service.detect_all_satellites() == 2

    events, _ = maneuver_detection_service.get_maneuver_events(10, 0)
    assert events[0]["delta_semi_major_km"] < 0 < events[1]["delta_semi_major_km"]


@pytest.mark.parametrize("after, maneuver_type", [
    (TILTED, "INCLINATION_CHANGE"),
    (with_elements(TILTED, mean_motion=15.48), "COMBINED"),
    (with_elements(ISS, mean_motion=15.4949), "NONE"),
])
def test_maneuver_is_classified_by_changed_elements(after, maneuver_type):
    detection = _detect(ISS, after)

    assert detection.maneuver_type == maneuver_type
    assert detection.is_maneuver is (maneuver_type != "NONE")


@pytest.mark.parametrize("before, after", [
    (_as_row(ISS, "2026-07-01T00:00:00+00:00"), _as_row(ISS, "2026-07-01T00:00:00+00:00")),
    (_as_row(ISS, "2026-07-02T00:00:00+00:00"), _as_row(ISS, "2026-07-01T00:00:00+00:00")),
    (_as_row(ISS, "not a date"), _as_row(ISS, "2026-07-01T00:00:00+00:00")),
    (_as_row(("", "bad", "bad"), "2026-06-30T00:00:00+00:00"), _as_row(ISS, "2026-07-01T00:00:00+00:00")),
])
def test_incomparable_tles_are_ignored(before, after):
    assert detect_maneuver(before, after) is None
