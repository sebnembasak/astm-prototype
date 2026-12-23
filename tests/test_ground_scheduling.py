from datetime import datetime, timedelta, timezone

import numpy as np
import pytest
from astropy import units as u
from astropy.coordinates import TEME, EarthLocation
from astropy.time import Time

from planner.ground_scheduler import schedule_passes
from processing.coord_utils import teme_to_geodetic, teme_to_itrs
from processing.ground_station import GroundStation, PassWindow, elevation_deg, windows_from_elevations
from processing.schedule_conflict import detect_conflicts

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


class TestDetectConflicts:
    def test_overlapping_windows_at_same_station_are_conflicts(self):
        w1 = make_window(sat_id=1, station_name="A", aos_offset_s=0, los_offset_s=100)
        w2 = make_window(sat_id=2, station_name="A", aos_offset_s=50, los_offset_s=150)
        w3 = make_window(sat_id=3, station_name="A", aos_offset_s=200, los_offset_s=300)
        w4 = make_window(sat_id=4, station_name="B", aos_offset_s=0, los_offset_s=50)

        conflicts = detect_conflicts([w1, w2, w3, w4])

        assert len(conflicts) == 1
        assert conflicts[0].station_name == "A"


class TestSchedulePasses:
    def test_non_overlapping_passes_all_assigned(self):
        windows = [
            make_window(sat_id=1, station_name="A", aos_offset_s=0, los_offset_s=100),
            make_window(sat_id=2, station_name="A", aos_offset_s=200, los_offset_s=300),
        ]
        result = schedule_passes(windows)

        assert result.total_passes == 2
        assert result.missed_passes == 0
        assert result.capacity_loss_ratio == 0.0
        assert result.station_utilization["A"] == 2

    def test_overlapping_passes_at_same_station_one_is_missed(self):
        w1 = make_window(sat_id=1, station_name="A", aos_offset_s=0, los_offset_s=100)
        w2 = make_window(sat_id=2, station_name="A", aos_offset_s=50, los_offset_s=150)
        result = schedule_passes([w1, w2])

        assert result.total_passes == 2
        assert result.missed_passes == 1
        assert result.capacity_loss_ratio == pytest.approx(0.5)

        assigned = [a for a in result.assignments if a.assigned]
        missed = [a for a in result.assignments if not a.assigned]
        assert len(assigned) == 1 and assigned[0].sat_id == 1
        assert len(missed) == 1 and missed[0].sat_id == 2

    def test_a_window_is_never_assigned_to_a_different_station(self):
        w1 = make_window(sat_id=1, station_name="A", aos_offset_s=0, los_offset_s=100)
        w2 = make_window(sat_id=2, station_name="A", aos_offset_s=50, los_offset_s=150)
        result = schedule_passes([w1, w2])

        missed = [a for a in result.assignments if not a.assigned]
        assert len(missed) == 1
        assert missed[0].sat_id == 2
        assert "B" not in result.station_utilization
