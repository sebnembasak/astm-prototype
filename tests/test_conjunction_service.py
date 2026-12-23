import math
from datetime import timedelta

import pytest

from ingest.tle_fetcher import save_tles
from processing.timeutil import parse_utc
from service.errors import OutdatedAlertError, StaleCatalogueError
from tests.tle_samples import GOES_16, ISS, ISS_EPOCH, with_elements, with_norad_id


def _count(temp_db, table: str) -> int:
    conn = temp_db.get_conn()
    try:
        return conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
    finally:
        conn.close()


def test_screening_flags_co_located_objects_as_docking(services):
    save_tles([ISS, with_norad_id(ISS, 99001, "ISS CLONE"), GOES_16])

    result = services.conjunction.run_conjunction_screening(analysis_start_time=ISS_EPOCH)

    assert result == {"screened_objects": 3, "stale_objects": 0, "processed_pairs": 1, "alerts_saved": 1}
    alerts, _ = services.conjunction.get_alerts(["DOCKING"], limit=10, offset=0)
    assert len(alerts) == 1
    assert {alerts[0]["sat1_name"], alerts[0]["sat2_name"]} == {"ISS (ZARYA)", "ISS CLONE"}
    assert alerts[0]["miss_distance_km"] < 1e-6


def test_screening_archives_previous_alerts(temp_db, services):
    save_tles([ISS, with_norad_id(ISS, 99001, "ISS CLONE")])

    services.conjunction.run_conjunction_screening(analysis_start_time=ISS_EPOCH)
    services.conjunction.run_conjunction_screening(analysis_start_time=ISS_EPOCH)

    assert _count(temp_db, "conjunction_alerts") == 1
    assert _count(temp_db, "conjunction_alerts_archive") == 1


def test_screening_covers_the_whole_window(services):
    # Both orbits share a node, so the objects meet half a revolution after starting far apart.
    crossing = with_elements(with_norad_id(ISS, 99003, "CROSSING"), inclination_deg=56.0)
    save_tles([ISS, crossing])

    services.conjunction.run_conjunction_screening(analysis_start_time=ISS_EPOCH)

    (alert,), _ = services.conjunction.get_alerts(["COLLISION"], limit=10, offset=0)
    assert parse_utc(alert["tca"]) - ISS_EPOCH > timedelta(minutes=30)
    assert alert["miss_distance_km"] < 5
    assert alert["rel_velocity_km_s"] > 0.5
    probability = alert["collision_probability"]
    assert services.conjunction.get_alerts(["COLLISION"], 10, 0, min_probability=probability)[1] == 1
    assert services.conjunction.get_alerts(["COLLISION"], 10, 0, min_probability=probability * 2)[1] == 0


def test_stale_tles_are_not_screened(services):
    save_tles([ISS, with_norad_id(ISS, 99001, "ISS CLONE"), GOES_16])

    with pytest.raises(StaleCatalogueError, match="3 TLEs are older than 3 days"):
        services.conjunction.run_conjunction_screening(analysis_start_time=ISS_EPOCH + timedelta(days=10))


def test_cdm_reproduces_the_alert(services):
    crossing = with_elements(with_norad_id(ISS, 99003, "CZ-4C R/B"), inclination_deg=56.0)
    save_tles([ISS, crossing])
    services.conjunction.run_conjunction_screening(analysis_start_time=ISS_EPOCH)
    (alert,), _ = services.conjunction.get_alerts(["COLLISION"], limit=10, offset=0)

    _, text = services.conjunction.export_cdm(alert["id"])

    lines = [line.split(" = ") for line in text.splitlines() if not line.startswith("COMMENT")]
    fields = [(key.strip(), value.split(" [")[0]) for key, value in lines]
    second_object = fields.index(("OBJECT", "OBJECT2"))
    message, target = dict(fields[:second_object]), dict(fields[second_object:])
    assert float(message["MISS_DISTANCE"]) == pytest.approx(alert["miss_distance_km"] * 1000, abs=0.1)
    assert float(message["COLLISION_PROBABILITY"]) == pytest.approx(alert["collision_probability"], rel=1e-5)
    assert (message["INTERNATIONAL_DESIGNATOR"], target["OBJECT_TYPE"]) == ("1998-067A", "ROCKET BODY")
    separation = [float(target[axis]) - float(message[axis]) for axis in "XYZ"]
    assert math.hypot(*separation) == pytest.approx(alert["miss_distance_km"], abs=1e-4)
    assert sum("[m**2" in value for _, value in lines) == 2 * 21  # Lower triangle of both 6x6 covariances.

    save_tles([with_elements(ISS, epoch=26182.5)])
    with pytest.raises(OutdatedAlertError):
        services.conjunction.export_cdm(alert["id"])
