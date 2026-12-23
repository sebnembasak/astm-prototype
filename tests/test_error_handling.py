import pytest

from backend.api.errors import ERROR_RESPONSES
from backend.models.db import get_conn
from processing.errors import InvalidTleError, PropagationError
from processing.propagator import tle_to_satrec
from service.errors import ServiceError
from tests.tle_samples import ISS, ISS_EPOCH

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


def test_invalid_catalogue_entries_are_skipped_and_logged(services, caplog):
    _add_satellite(1)
    _add_satellite(2, "broken", "broken")

    rows = services.tle.get_satellites_by_orbit_profile(
        inclination_range_deg=(0, 180), altitude_range_km=(0, 50000),
    )

    assert [satellite.norad_id for satellite in rows] == [1]
    assert "Skipped 1 catalogue entries" in caplog.text


def test_unknown_satellites_return_404(client):
    maneuver = {"primary_norad_id": 1, "secondary_norad_id": 2, "tca": "2026-07-01T00:00:00"}

    for path in ("/tle/1", "/orbit/propagate/1", "/ssa/prediction/1", "/maneuver-detection/events?norad_id=1"):
        assert client.get(path).status_code == 404, path
    assert client.post("/maneuver/calculate", json=maneuver).status_code == 404


def test_every_service_error_has_a_response():
    assert set(ServiceError.__subclasses__()) <= set(ERROR_RESPONSES)


def test_unpropagatable_satellite_returns_422(client, services, monkeypatch):
    def decayed(*_, **__):
        raise PropagationError(ISS_EPOCH, 6)
    monkeypatch.setattr(services.propagation, "propagate_satellite", decayed)

    response = client.get("/orbit/propagate/1")

    assert response.status_code == 422
    assert "SGP4 hata kodu 6" in response.json()["detail"]
