import sqlite3

import pytest
from fastapi.testclient import TestClient

from backend.models.db import get_conn, init_db
from main import create_app
from processing.errors import InvalidTleError, PropagationError
from processing.propagator import orbit_params_from_tle, tle_to_satrec
from service.conjunction_service import conjunction_service
from service.maintenance_service import MaintenanceService
from service.propagation_service import propagation_service
from service.ssa_service import SSAService
from service.tle_service import tle_service
from tests.conftest import TEST_API_KEY
from tests.tle_samples import ISS

_, ISS_LINE1, ISS_LINE2 = ISS


def _add_satellite(norad_id, line1=ISS_LINE1, line2=ISS_LINE2):
    conn = get_conn()
    cur = conn.execute(
        "INSERT INTO raw_tles (norad_id, sat_name, line1, line2, epoch) VALUES (?, ?, ?, ?, ?)",
        (norad_id, f"SAT-{norad_id}", line1, line2, "2026-07-01T00:00:00"),
    )
    conn.commit()
    conn.close()
    return cur.lastrowid


@pytest.mark.parametrize("lines", [("", ""), (None, None), ("1 garbage", "2 garbage")])
def test_malformed_tle_is_rejected(lines):
    with pytest.raises(InvalidTleError):
        tle_to_satrec(*lines)
    with pytest.raises(InvalidTleError):
        orbit_params_from_tle(*lines)


def test_invalid_catalogue_entries_are_skipped_and_logged(temp_db, caplog):
    valid = _add_satellite(1)
    _add_satellite(2, "broken", "broken")

    rows = tle_service.get_satellites_by_orbit_profile(
        inclination_range_deg=(0, 180), altitude_range_km=(0, 50000),
    )

    assert [row["id"] for row in rows] == [valid]
    assert "Skipped 1 catalogue entries" in caplog.text


def test_database_errors_are_not_reported_as_empty_catalogue(isolated_settings):
    with pytest.raises(sqlite3.OperationalError):
        tle_service.get_total_count()


def test_norad_column_is_added_to_legacy_database(isolated_settings):
    conn = get_conn()
    conn.execute(
        "CREATE TABLE raw_tles "
        "(id INTEGER PRIMARY KEY, sat_name TEXT, line1 TEXT, line2 TEXT, epoch TEXT, source TEXT, fetched_at TEXT)"
    )
    conn.commit()
    conn.close()

    init_db()

    conn = get_conn()
    columns = {row["name"] for row in conn.execute("PRAGMA table_info(raw_tles)")}
    conn.close()
    assert "norad_id" in columns


def test_failed_bstar_regression_keeps_the_satellite_altitude(monkeypatch):
    def broken_regression(*_):
        raise ValueError("bad epoch")
    monkeypatch.setattr("service.maintenance_service._bstar_regression", broken_regression)
    satrec = tle_to_satrec(ISS_LINE1, ISS_LINE2)

    _, (detail,) = MaintenanceService()._build_weights([(25544, "ISS", satrec)], None)

    assert detail.bstar == satrec.bstar
    assert detail.bstar_source == "snapshot"
    assert detail.altitude_km > 300


def test_unknown_satellites_return_404(client):
    maneuver = {"sat_id_primary": 1, "sat_id_secondary": 2, "tca": "2026-07-01T00:00:00"}

    assert client.get("/orbit/propagate/1").status_code == 404
    assert client.post("/maneuver/calculate", json=maneuver).status_code == 404


def test_unpropagatable_satellite_returns_422(client, monkeypatch):
    def decayed(*_, **__):
        raise PropagationError("SGP4 hata kodu 6")
    monkeypatch.setattr(propagation_service, "propagate_satellite", decayed)

    response = client.get("/orbit/propagate/1")

    assert (response.status_code, response.json()) == (422, {"detail": "SGP4 hata kodu 6"})


def test_maintenance_errors_keep_their_status(client):
    assert client.post(
        "/maintenance/analyze", json={"station_name": "Yok", "duration_hours": 2},
    ).status_code == 422
    assert client.post(
        "/maintenance/analyze", json={"station_name": "Ankara", "duration_hours": 2},
    ).status_code == 503


def test_ssa_operations_without_data_return_409(client, monkeypatch):
    monkeypatch.setattr("backend.api.router_ssa.ssa_service", SSAService())

    assert client.post("/ssa/train").status_code == 409
    assert client.post("/ssa/run-analysis").status_code == 409


def test_corrupt_ssa_model_is_logged(tmp_path, caplog):
    (tmp_path / "ssa_model.joblib").write_bytes(b"not a model")

    assert SSAService().ensure_models_loaded() is False
    assert "could not be loaded" in caplog.text


def test_unexpected_errors_do_not_leak_details(temp_db, api_key, monkeypatch):
    def broken():
        raise KeyError("internal detail")
    monkeypatch.setattr(conjunction_service, "run_conjunction_screening", broken)

    with TestClient(create_app(), raise_server_exceptions=False) as client:
        response = client.post("/conjunctions/run-screening", headers={"X-API-Key": TEST_API_KEY})

    assert response.status_code == 500
    assert response.json() == {"detail": "Beklenmeyen bir sunucu hatası oluştu."}
