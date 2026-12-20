from datetime import datetime, timezone

from ingest.tle_fetcher import save_tles
from service.conjunction_service import conjunction_service
from service.tle_service import tle_service

ISS = (
    "ISS (ZARYA)",
    "1 25544U 98067A   26182.12120860  .00006925  00000+0  13146-3 0  9998",
    "2 25544  51.6311 231.1150 0004254 253.5517 106.5005 15.49499881573915",
)
GOES_16 = (
    "GOES 16",
    "1 41866U 16071A   26182.18169632 -.00000081  00000+0  00000+0 0  9993",
    "2 41866   0.3742  85.5173 0000590  24.6634 129.7792  1.00272074 35245",
)
ISS_EPOCH = datetime(2026, 7, 1, 3, 0, tzinfo=timezone.utc)


def _checksum(line: str) -> str:
    total = sum(int(c) if c.isdigit() else 1 if c == "-" else 0 for c in line[:68])
    return str(total % 10)


def _with_norad_id(tle, norad_id: int, name: str):
    """Return a copy of ``tle`` under another catalogue number with valid checksums."""
    _, line1, line2 = tle
    line1 = f"{line1[:2]}{norad_id:05d}{line1[7:68]}"
    line2 = f"{line2[:2]}{norad_id:05d}{line2[7:68]}"
    return name, line1 + _checksum(line1), line2 + _checksum(line2)


def _count(temp_db, table: str) -> int:
    conn = temp_db.get_conn()
    try:
        return conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
    finally:
        conn.close()


def test_get_all_tles_returns_entire_catalogue(temp_db):
    blocks = [_with_norad_id(ISS, norad_id, f"OBJ {norad_id}") for norad_id in range(10000, 15001)]
    save_tles(blocks)

    assert len(tle_service.get_all_tles()) == 5001


def test_screening_flags_co_located_objects_as_docking(temp_db):
    save_tles([ISS, _with_norad_id(ISS, 99001, "ISS CLONE"), GOES_16])

    result = conjunction_service.run_conjunction_screening(analysis_start_time=ISS_EPOCH)

    assert result == {"status": "completed", "processed_pairs": 1, "alerts_saved": 1}
    alerts = conjunction_service.get_alerts(event_type="DOCKING")["items"]
    assert len(alerts) == 1
    assert {alerts[0]["sat1_name"], alerts[0]["sat2_name"]} == {"ISS (ZARYA)", "ISS CLONE"}
    assert alerts[0]["miss_distance_km"] < 1e-6


def test_screening_archives_previous_alerts(temp_db):
    save_tles([ISS, _with_norad_id(ISS, 99001, "ISS CLONE")])

    conjunction_service.run_conjunction_screening(analysis_start_time=ISS_EPOCH)
    conjunction_service.run_conjunction_screening(analysis_start_time=ISS_EPOCH)

    assert _count(temp_db, "conjunction_alerts") == 1
    assert _count(temp_db, "conjunction_alerts_archive") == 1


def test_screening_requires_at_least_two_objects(temp_db):
    save_tles([GOES_16])

    result = conjunction_service.run_conjunction_screening(analysis_start_time=ISS_EPOCH)

    assert result == {"status": "insufficient_data", "processed_pairs": 0, "alerts_saved": 0}
