import pytest

from backend.models.db import connection
from ingest.tle_fetcher import save_tles
from processing.propagator import tle_to_satrec
from service.maneuver_detection_service import maneuver_detection_service
from tests.tle_samples import GOES_16, ISS, with_elements

ISS_INCLINATION, ISS_MEAN_MOTION = 51.6311, 15.49499881
BEFORE = with_elements(ISS, epoch=26180.5)
RAISED = with_elements(ISS, epoch=26181.5, mean_motion=15.48)
TILTED = with_elements(ISS, epoch=26181.5, inclination_deg=ISS_INCLINATION + 0.05)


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


@pytest.mark.parametrize("after, maneuver_type", [
    (TILTED, "INCLINATION_CHANGE"),
    (with_elements(TILTED, mean_motion=15.48), "COMBINED"),
])
def test_maneuver_is_classified_by_changed_elements(temp_db, after, maneuver_type):
    save_tles([BEFORE])
    save_tles([after])

    maneuver_detection_service.detect_all_satellites()

    assert maneuver_detection_service.get_maneuver_events(10, 0)[0][0]["maneuver_type"] == maneuver_type


def test_natural_decay_is_not_a_maneuver(temp_db):
    days, strong_drag = 9, with_elements(BEFORE, bstar="50000-3")
    satrec = tle_to_satrec(*strong_drag[1:])
    satrec.sgp4(satrec.jdsatepoch, satrec.jdsatepochF)
    initial = satrec.nm
    satrec.sgp4(satrec.jdsatepoch + days, satrec.jdsatepochF)
    decayed_mean_motion = ISS_MEAN_MOTION * satrec.nm / initial
    save_tles([strong_drag])
    save_tles([with_elements(strong_drag, epoch=26180.5 + days, mean_motion=decayed_mean_motion)])

    assert decayed_mean_motion > ISS_MEAN_MOTION + 0.005
    assert maneuver_detection_service.detect_all_satellites() == 0


def test_rescan_removes_events_that_are_no_longer_detected(temp_db):
    save_tles([BEFORE])
    save_tles([RAISED])
    maneuver_detection_service.detect_all_satellites()
    with connection() as conn:
        conn.execute("UPDATE maneuver_events SET epoch_after = 'obsolete'")

    assert maneuver_detection_service.detect_all_satellites() == 1
    assert maneuver_detection_service.get_maneuver_events(10, 0)[1] == 1
