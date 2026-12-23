from datetime import datetime, timedelta, timezone

import numpy as np
import pytest
from astropy import units as u
from astropy.coordinates import TEME, EarthLocation
from astropy.time import Time

from planner.ground_scheduler import contact_capacity
from processing.coord_utils import teme_to_geodetic, teme_to_itrs
from processing.ground_station import GroundStation, PassWindow, elevation_deg, windows_from_elevations

EPOCH = datetime(2026, 1, 1, tzinfo=timezone.utc)


def make_window(sat_id, station_name, aos_offset_s, los_offset_s, max_elev=45.0, sat_name=None):
    return PassWindow(
        sat_id=sat_id,
        sat_name=sat_name or f"SAT-{sat_id}",
        station_name=station_name,
        aos=EPOCH + timedelta(seconds=aos_offset_s),
        los=EPOCH + timedelta(seconds=los_offset_s),
        max_elevation_deg=max_elev,
    )


class TestElevationDeg:
    STATION = GroundStation(name="Ankara", lat_deg=39.93, lon_deg=32.86, alt_km=0.9)

    @staticmethod
    def teme_position(lat_deg, lon_deg, height_km):
        location = EarthLocation(lat=lat_deg * u.deg, lon=lon_deg * u.deg, height=height_km * u.km)
        time = Time(EPOCH)
        return location.get_itrs(time).transform_to(TEME(obstime=time)).cartesian.xyz.to_value(u.km)

    def elevation_of(self, *geodetic_position):
        r_itrs = teme_to_itrs(self.teme_position(*geodetic_position)[np.newaxis], [EPOCH])
        return elevation_deg(r_itrs, self.STATION)[0]

    def test_overhead_and_antipodal_satellites(self):
        assert self.elevation_of(39.93, 32.86, 500) == pytest.approx(90, abs=1e-3)
        assert self.elevation_of(-39.93, -147.14, 500) == pytest.approx(-90, abs=0.5)

    def test_ground_track_uses_geodetic_coordinates(self):
        r_teme = self.teme_position(39.93, -170.0, 500)

        position = teme_to_geodetic(r_teme[np.newaxis], [EPOCH])

        assert np.ravel(position) == pytest.approx([39.93, -170.0, 500], abs=1e-6)


def test_passes_are_interpolated_between_elevation_samples():
    # Trapezoid profile sampled every 60 s; the threshold is 10 degrees.
    elevations = [-20, -20, -5, 10, 25, 25, 10, -5, -20, -20, -20]
    times = [EPOCH + timedelta(seconds=60 * i) for i in range(len(elevations))]
    station = GroundStation(name="TestStation", lat_deg=0.0, lon_deg=0.0, min_elevation_deg=10.0)

    (window,) = windows_from_elevations(1, "SAT-1", station, times, elevations, step_seconds=60)

    assert (window.aos - EPOCH).total_seconds() == pytest.approx(180.0)
    assert (window.los - EPOCH).total_seconds() == pytest.approx(360.0)
    assert window.max_elevation_deg == pytest.approx(25.0)


def test_pass_in_progress_at_either_end_is_cut():
    times = [EPOCH + timedelta(seconds=60 * i) for i in range(5)]
    station = GroundStation(name="TestStation", lat_deg=0.0, lon_deg=0.0, min_elevation_deg=10.0)

    first, last = windows_from_elevations(1, "SAT-1", station, times, [30, 0, -10, 0, 20], step_seconds=60)

    assert first.aos == times[0]
    assert last.los == times[-1]


class TestContactCapacity:
    def test_overlapping_satellites_share_one_station(self):
        windows = [make_window(1, "A", 0, 100), make_window(2, "A", 50, 150)]

        capacity = contact_capacity(windows, num_satellites=2, demand_s=100)

        assert (capacity.demand_s, capacity.visible_s, capacity.delivered_s) == (200, 200, 150)
        assert capacity.stations_busy_s == 50
        assert capacity.out_of_view_s == 0

    def test_satellite_seen_by_two_stations_is_served_once(self):
        windows = [make_window(1, "A", 0, 100), make_window(1, "B", 0, 100)]

        capacity = contact_capacity(windows, num_satellites=1, demand_s=300)

        assert capacity.delivered_s == 100
        assert capacity.out_of_view_s == 200

    def test_second_station_resolves_the_conflict(self):
        windows = [make_window(1, "A", 0, 100), make_window(2, "A", 0, 100), make_window(2, "B", 0, 100)]

        assert contact_capacity(windows, num_satellites=2, demand_s=100).unmet_ratio == 0.0
