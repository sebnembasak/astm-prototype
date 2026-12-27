import pytest

from backend.models.db import connection
from ingest.tle_fetcher import save_tles
from processing.propagator import tle_to_satrec
from tests.tle_samples import GOES_16, ISS, with_elements, with_norad_id

ISS_INCLINATION, ISS_MEAN_MOTION = 51.6311, 15.49499881
BEFORE = with_elements(ISS, epoch=26180.5)
RAISED = with_elements(ISS, epoch=26181.5, mean_motion=15.48)
TILTED = with_elements(ISS, epoch=26181.5, inclination_deg=ISS_INCLINATION + 0.05)


def test_orbit_raise_is_stored_with_its_delta_v(services):
    save_tles([BEFORE])
    save_tles([RAISED, GOES_16])

    assert services.maneuver_detection.detect_all_satellites() == 1

    (event,), total = services.maneuver_detection.get_maneuver_events(10, 0)
    assert total == 1
    assert (event["norad_id"], event["sat_name"]) == (25544, ISS[0])
    assert event["maneuver_type"] == "ALTITUDE_CHANGE"
    assert event["dt_hours"] == pytest.approx(24)
    # Circular orbit: dv = v / 3 * dn / n with v = 7.66 km/s.
    expected_dv = 7660 / 3 * (ISS_MEAN_MOTION - 15.48) / ISS_MEAN_MOTION
    assert event["estimated_dv_m_s"] == pytest.approx(expected_dv, rel=0.01)

    altitudes = services.maneuver_detection.get_altitude_history(event["id"])
    raised_by = altitudes["measured"][-1]["altitude_km"] - altitudes["predicted"][-1]["altitude_km"]
    assert raised_by == pytest.approx(event["delta_semi_major_km"], rel=0.05)


def test_distant_tles_are_not_compared(services):
    save_tles([BEFORE])
    save_tles([with_elements(RAISED, epoch=26196.5)])

    assert services.maneuver_detection.detect_all_satellites() == 0


def test_debris_cannot_maneuver(services):
    save_tles([with_norad_id(BEFORE, 90003, "COSMOS 2251 DEB")])
    save_tles([with_norad_id(RAISED, 90003, "COSMOS 2251 DEB")])

    assert services.maneuver_detection.detect_all_satellites() == 0


def test_docked_objects_are_one_event(services):
    save_tles([BEFORE, with_norad_id(BEFORE, 90002, "DOCKED")])
    save_tles([RAISED, with_norad_id(RAISED, 90002, "DOCKED")])
    services.maneuver_detection.detect_all_satellites()

    (event,), total = services.maneuver_detection.get_maneuver_events(10, 0)

    assert (total, event["norad_id"], set(event["sat_names"])) == (1, 25544, {ISS[0], "DOCKED"})


def test_repeated_scan_adds_no_duplicates(services):
    save_tles([BEFORE])
    save_tles([RAISED])

    assert services.maneuver_detection.detect_all_satellites() == 1
    assert services.maneuver_detection.detect_all_satellites() == 0
    assert services.maneuver_detection.get_maneuver_events(10, 0)[1] == 1


@pytest.mark.parametrize("after, maneuver_type", [
    (TILTED, "INCLINATION_CHANGE"),
    (with_elements(TILTED, mean_motion=15.48), "COMBINED"),
])
def test_maneuver_is_classified_by_changed_elements(services, after, maneuver_type):
    save_tles([BEFORE])
    save_tles([after])

    services.maneuver_detection.detect_all_satellites()

    assert services.maneuver_detection.get_maneuver_events(10, 0)[0][0]["maneuver_type"] == maneuver_type


def test_natural_decay_is_not_a_maneuver(services):
    days, strong_drag = 9, with_elements(BEFORE, bstar="50000-3")
    satrec = tle_to_satrec(*strong_drag[1:])
    satrec.sgp4(satrec.jdsatepoch, satrec.jdsatepochF)
    initial = satrec.nm
    satrec.sgp4(satrec.jdsatepoch + days, satrec.jdsatepochF)
    decayed_mean_motion = ISS_MEAN_MOTION * satrec.nm / initial
    save_tles([strong_drag])
    save_tles([with_elements(strong_drag, epoch=26180.5 + days, mean_motion=decayed_mean_motion)])

    assert decayed_mean_motion > ISS_MEAN_MOTION + 0.005
    assert services.maneuver_detection.detect_all_satellites() == 0


def test_rescan_removes_events_that_are_no_longer_detected(services):
    save_tles([BEFORE])
    save_tles([RAISED])
    services.maneuver_detection.detect_all_satellites()
    with connection() as conn:
        conn.execute("UPDATE maneuver_events SET epoch_after = 'obsolete'")

    assert services.maneuver_detection.detect_all_satellites() == 1
    assert services.maneuver_detection.get_maneuver_events(10, 0)[1] == 1
