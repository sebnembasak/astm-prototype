import pytest

from backend.models.db import get_conn
from processing.errors import InvalidTleError, PropagationError
from processing.propagator import orbit_params_from_tle, tle_to_satrec
from service.propagation_service import propagation_service
from service.tle_service import tle_service
from tests.tle_samples import ISS

_, ISS_LINE1, ISS_LINE2 = ISS


def _add_satellite(norad_id, line1=ISS_LINE1, line2=ISS_LINE2):
    conn = get_conn()
    conn.execute(
        "INSERT INTO raw_tles (norad_id, sat_name, line1, line2, epoch) VALUES (?, ?, ?, ?, ?)",
        (norad_id, f"SAT-{norad_id}", line1, line2, "2026-07-01T00:00:00"),
    )
    conn.commit()
    conn.close()


@pytest.mark.parametrize("lines", [(None, None), ("1 garbage", "2 garbage")])
def test_malformed_tle_is_rejected(lines):
    with pytest.raises(InvalidTleError):
        tle_to_satrec(*lines)
    with pytest.raises(InvalidTleError):
        orbit_params_from_tle(*lines)


def test_invalid_catalogue_entries_are_skipped_and_logged(temp_db, caplog):
    _add_satellite(1)
    _add_satellite(2, "broken", "broken")

    rows = tle_service.get_satellites_by_orbit_profile(
        inclination_range_deg=(0, 180), altitude_range_km=(0, 50000),
    )

    assert [row["norad_id"] for row in rows] == [1]
    assert "Skipped 1 catalogue entries" in caplog.text


def test_unknown_satellites_return_404(client):
    maneuver = {"primary_norad_id": 1, "secondary_norad_id": 2, "tca": "2026-07-01T00:00:00"}

    for path in ("/tle/1", "/orbit/propagate/1", "/ssa/prediction/1", "/maneuver-detection/events?norad_id=1"):
        assert client.get(path).status_code == 404, path
    assert client.post("/maneuver/calculate", json=maneuver).status_code == 404


def test_unpropagatable_satellite_returns_422(client, monkeypatch):
    def decayed(*_, **__):
        raise PropagationError("SGP4 hata kodu 6")
    monkeypatch.setattr(propagation_service, "propagate_satellite", decayed)

    response = client.get("/orbit/propagate/1")

    assert (response.status_code, response.json()) == (422, {"detail": "SGP4 hata kodu 6"})
