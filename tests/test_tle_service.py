import pytest

from ingest.tle_fetcher import parse_epoch, save_tles
from service.tle_service import tle_service
from tests.tle_samples import GOES_16, ISS, with_elements, with_norad_id


def test_history_ends_with_the_current_tle(temp_db):
    epochs = [26180.5, 26181.5, 26182.5]
    versions = [with_elements(ISS, epoch=epoch) for epoch in epochs]
    for version in versions:
        save_tles([version])

    history = tle_service.get_tle_history(25544)

    assert [entry["epoch"] for entry in history] == [parse_epoch(line1) for _, line1, _ in versions]
    assert [entry["archived_at"] is None for entry in history] == [False, False, True]


def test_unknown_satellite_has_no_data(temp_db):
    assert tle_service.get_satellite(1) is None
    assert tle_service.get_satrec(1) is None
    assert tle_service.get_tle_history(1) == []


def test_satrec_belongs_to_the_requested_satellite(temp_db):
    save_tles([ISS, GOES_16])

    assert tle_service.get_satrec(41866).satnum == 41866


def test_orbit_profile_returns_closest_matches_first(temp_db):
    far = with_elements(with_norad_id(ISS, 90001, "FAR"), inclination_deg=60.0)
    near = with_elements(with_norad_id(ISS, 90002, "NEAR"), inclination_deg=52.0)
    save_tles([far, near, GOES_16])

    def names(limit):
        rows = tle_service.get_satellites_by_orbit_profile(
            limit=limit, inclination_range_deg=(50, 65), altitude_range_km=(300, 600),
            target_altitude_km=420, target_inclination_deg=51.6,
        )
        return [row["sat_name"] for row in rows]

    assert names(limit=10) == ["NEAR", "FAR"]
    assert names(limit=1) == ["NEAR"]


def test_orbit_profile_reports_the_orbit(temp_db):
    save_tles([ISS])

    (row,) = tle_service.get_satellites_by_orbit_profile(
        inclination_range_deg=(50, 53), altitude_range_km=(300, 600),
    )

    assert row["inclination_deg"] == pytest.approx(51.6311)
    assert row["altitude_km"] == pytest.approx(420, abs=10)
