from ingest.tle_fetcher import save_tles
from service.conjunction_service import conjunction_service
from service.tle_service import tle_service
from tests.tle_samples import GOES_16, ISS, ISS_EPOCH, with_norad_id


def _count(temp_db, table: str) -> int:
    conn = temp_db.get_conn()
    try:
        return conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
    finally:
        conn.close()


def test_get_all_tles_returns_entire_catalogue(temp_db):
    blocks = [with_norad_id(ISS, norad_id, f"OBJ {norad_id}") for norad_id in range(10000, 15001)]
    save_tles(blocks)

    assert len(tle_service.get_all_tles()) == 5001


def test_screening_flags_co_located_objects_as_docking(temp_db):
    save_tles([ISS, with_norad_id(ISS, 99001, "ISS CLONE"), GOES_16])

    result = conjunction_service.run_conjunction_screening(analysis_start_time=ISS_EPOCH)

    assert result == {"status": "completed", "processed_pairs": 1, "alerts_saved": 1}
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


def test_screening_requires_at_least_two_objects(temp_db):
    save_tles([GOES_16])

    result = conjunction_service.run_conjunction_screening(analysis_start_time=ISS_EPOCH)

    assert result == {"status": "insufficient_data", "processed_pairs": 0, "alerts_saved": 0}
