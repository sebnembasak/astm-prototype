from datetime import timedelta

import pytest

from ingest.tle_fetcher import save_tles
from processing.timeutil import parse_utc
from service.conjunction_service import conjunction_service
from service.errors import EmptyCatalogueError
from tests.tle_samples import GOES_16, ISS, ISS_EPOCH, with_elements, with_norad_id


def _count(temp_db, table: str) -> int:
    conn = temp_db.get_conn()
    try:
        return conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
    finally:
        conn.close()


def test_screening_flags_co_located_objects_as_docking(temp_db):
    save_tles([ISS, with_norad_id(ISS, 99001, "ISS CLONE"), GOES_16])

    result = conjunction_service.run_conjunction_screening(analysis_start_time=ISS_EPOCH)

    assert result == {"screened_objects": 3, "stale_objects": 0, "processed_pairs": 1, "alerts_saved": 1}
    alerts, _ = conjunction_service.get_alerts(["DOCKING"], limit=10, offset=0)
    assert len(alerts) == 1
    assert {alerts[0]["sat1_name"], alerts[0]["sat2_name"]} == {"ISS (ZARYA)", "ISS CLONE"}
    assert alerts[0]["miss_distance_km"] < 1e-6


def test_screening_archives_previous_alerts(temp_db):
    save_tles([ISS, with_norad_id(ISS, 99001, "ISS CLONE")])

    conjunction_service.run_conjunction_screening(analysis_start_time=ISS_EPOCH)
    conjunction_service.run_conjunction_screening(analysis_start_time=ISS_EPOCH)

    assert _count(temp_db, "conjunction_alerts") == 1
    assert _count(temp_db, "conjunction_alerts_archive") == 1


def test_screening_covers_the_whole_window(temp_db):
    # Both orbits share a node, so the objects meet half a revolution after starting far apart.
    crossing = with_elements(with_norad_id(ISS, 99003, "CROSSING"), inclination_deg=56.0)
    save_tles([ISS, crossing])

    conjunction_service.run_conjunction_screening(analysis_start_time=ISS_EPOCH)

    (alert,), _ = conjunction_service.get_alerts(["COLLISION"], limit=10, offset=0)
    assert parse_utc(alert["tca"]) - ISS_EPOCH > timedelta(minutes=30)
    assert alert["miss_distance_km"] < 5
    assert alert["rel_velocity_km_s"] > 0.5
    probability = alert["collision_probability"]
    assert conjunction_service.get_alerts(["COLLISION"], 10, 0, min_probability=probability)[1] == 1
    assert conjunction_service.get_alerts(["COLLISION"], 10, 0, min_probability=probability * 2)[1] == 0


def test_stale_tles_are_not_screened(temp_db):
    save_tles([ISS, with_norad_id(ISS, 99001, "ISS CLONE"), GOES_16])

    with pytest.raises(EmptyCatalogueError, match="3 kayıt 3 günden eski"):
        conjunction_service.run_conjunction_screening(analysis_start_time=ISS_EPOCH + timedelta(days=10))
