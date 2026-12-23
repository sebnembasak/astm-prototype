from types import SimpleNamespace

import pytest

from ingest.tle_fetcher import save_tles
from processing.errors import PropagationError
from service import conjunction_service as service_module
from service.conjunction_service import conjunction_service
from tests.tle_samples import GOES_16, ISS, ISS_EPOCH, with_norad_id


def _count(temp_db, table: str) -> int:
    conn = temp_db.get_conn()
    try:
        return conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
    finally:
        conn.close()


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


def test_screening_skips_objects_that_cannot_be_propagated(temp_db, monkeypatch, caplog):
    caplog.set_level("INFO")
    save_tles([ISS, with_norad_id(ISS, 99001, "ISS CLONE"), with_norad_id(ISS, 99002, "DECAYED")])
    propagate = service_module.propagate_satrec_single

    def fail_for_decayed(satrec, when):
        if satrec.satnum == 99002:
            raise PropagationError("SGP4 hata kodu 6")
        return propagate(satrec, when)
    monkeypatch.setattr(service_module, "propagate_satrec_single", fail_for_decayed)

    result = conjunction_service.run_conjunction_screening(analysis_start_time=ISS_EPOCH)

    assert result["alerts_saved"] == 1
    assert "Skipped 1 TLEs" in caplog.text


@pytest.mark.parametrize("event_type, score, miss_distance_km, saved", [
    ("COLLISION", 0.05, 149.9, True),
    ("COLLISION", 0.049, 1.0, False),
    ("COLLISION", 0.9, 150.0, False),
    ("DOCKING", 0.0, 500.0, True),
])
def test_only_relevant_conjunctions_are_saved(event_type, score, miss_distance_km, saved):
    conjunction = SimpleNamespace(event_type=event_type, score=score, miss_distance_km=miss_distance_km)

    assert conjunction_service._should_save(conjunction) is saved
