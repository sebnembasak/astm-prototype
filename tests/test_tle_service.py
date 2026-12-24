from ingest.gp_csv import tle_epoch
from ingest.tle_fetcher import save_tles
from tests.tle_samples import GOES_16, ISS, with_elements, with_norad_id


def test_history_ends_with_the_current_tle(services):
    epochs = [26180.5, 26181.5, 26182.5]
    versions = [with_elements(ISS, epoch=epoch) for epoch in epochs]
    for version in versions:
        save_tles([version])

    history = services.tle.get_tle_history(25544)

    assert [entry["epoch"] for entry in history] == [tle_epoch(line1).isoformat() for _, line1, _ in versions]
    assert [entry["archived_at"] is None for entry in history] == [False, False, True]


def test_orbit_profile_returns_closest_matches_first(services):
    far = with_elements(with_norad_id(ISS, 90001, "FAR"), inclination_deg=60.0)
    near = with_elements(with_norad_id(ISS, 90002, "NEAR"), inclination_deg=52.0)
    save_tles([far, near, GOES_16])

    def names(limit, always_include=()):
        rows = services.tle.get_satellites_by_orbit_profile(
            limit=limit, always_include=always_include, inclination_range_deg=(50, 65), altitude_range_km=(300, 600),
            target_altitude_km=420, target_inclination_deg=51.6,
        )
        return [satellite.name for satellite in rows]

    assert names(limit=10) == ["NEAR", "FAR"]
    assert names(limit=1) == ["NEAR"]
    assert names(limit=2, always_include=[41866]) == ["GOES 16", "NEAR"]
    assert names(limit=1, always_include=[41866]) == ["GOES 16"]
