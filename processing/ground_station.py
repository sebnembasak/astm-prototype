from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import List, Optional, Tuple

import numpy as np
from astropy import units as u
from astropy.coordinates import EarthLocation
from sgp4.api import Satrec

from ground_scheduling_config import DEFAULT_MIN_ELEVATION_DEG, DEFAULT_PASS_SCAN_STEP_SECONDS, DEFAULT_STATION_ALT_KM
from processing.coord_utils import teme_to_itrs
from processing.propagator import propagate_grid

MAX_POSITIONS_IN_MEMORY = 200_000


@dataclass
class GroundStation:
    """Ground station location and minimum usable elevation."""
    name: str
    lat_deg: float
    lon_deg: float
    alt_km: float = DEFAULT_STATION_ALT_KM
    min_elevation_deg: float = DEFAULT_MIN_ELEVATION_DEG


@dataclass
class PassWindow:
    """A single satellite pass over a station, from AOS to LOS."""
    sat_id: int
    sat_name: str
    station_name: str
    aos: datetime
    los: datetime
    max_elevation_deg: float

    @property
    def duration_s(self) -> float:
        return (self.los - self.aos).total_seconds()


def elevation_deg(r_itrs_km: np.ndarray, station: GroundStation) -> np.ndarray:
    """Geometric elevation (deg) above the station's horizon for ITRS positions of shape ``(..., 3)``.

    Plain geometry is used on purpose: astropy's transform from geocentric ITRS
    to AltAz is off by up to 0.06 degrees for objects this close to Earth.
    """
    location = EarthLocation(
        lat=station.lat_deg * u.deg, lon=station.lon_deg * u.deg, height=station.alt_km * u.km
    )
    lat, lon = np.radians(station.lat_deg), np.radians(station.lon_deg)
    zenith = np.array([np.cos(lat) * np.cos(lon), np.cos(lat) * np.sin(lon), np.sin(lat)])

    line_of_sight = r_itrs_km - u.Quantity(location.geocentric).to_value(u.km)
    return np.degrees(np.arcsin(line_of_sight @ zenith / np.linalg.norm(line_of_sight, axis=-1)))


def windows_from_elevations(
        sat_id: int,
        sat_name: str,
        station: GroundStation,
        times: List[datetime],
        elevations: List[float],
        step_seconds: int,
) -> List[PassWindow]:
    """Turn an elevation series into passes.

    AOS and LOS are the upward and downward crossings of the station's minimum
    elevation, linearly interpolated between samples. A pass in progress at
    either end of the series is cut there.
    """
    windows: List[PassWindow] = []
    in_pass = elevations[0] >= station.min_elevation_deg
    aos_time: Optional[datetime] = times[0] if in_pass else None
    max_elev = elevations[0]

    for i in range(1, len(times)):
        t_prev = times[i - 1]
        e_prev, e_curr = elevations[i - 1], elevations[i]

        if not in_pass and e_prev < station.min_elevation_deg <= e_curr:
            frac = (station.min_elevation_deg - e_prev) / (e_curr - e_prev)
            aos_time = t_prev + timedelta(seconds=frac * step_seconds)
            in_pass = True
            max_elev = max(e_prev, e_curr)
        elif in_pass:
            max_elev = max(max_elev, e_curr)
            if e_prev >= station.min_elevation_deg > e_curr:
                frac = (e_prev - station.min_elevation_deg) / (e_prev - e_curr)
                los_time = t_prev + timedelta(seconds=frac * step_seconds)
                windows.append(PassWindow(
                    sat_id=sat_id, sat_name=sat_name, station_name=station.name,
                    aos=aos_time, los=los_time, max_elevation_deg=max_elev,
                ))
                in_pass = False

    if in_pass:
        windows.append(PassWindow(
            sat_id=sat_id, sat_name=sat_name, station_name=station.name,
            aos=aos_time, los=times[-1], max_elevation_deg=max_elev,
        ))
    return windows


def compute_all_pass_windows(
        satellites: List[Tuple[int, str, Satrec]],
        stations: List[GroundStation],
        start_utc: datetime,
        end_utc: datetime,
        step_seconds: int = DEFAULT_PASS_SCAN_STEP_SECONDS,
) -> List[PassWindow]:
    """Passes of every satellite over every station within ``[start_utc, end_utc]``.

    Raises:
        PropagationError: If any satellite cannot be propagated over the interval.
    """
    if not satellites:
        return []

    n_steps = int((end_utc - start_utc).total_seconds() // step_seconds) + 1
    times = [start_utc + timedelta(seconds=i * step_seconds) for i in range(n_steps)]
    batch_size = max(1, MAX_POSITIONS_IN_MEMORY // n_steps)

    windows: List[PassWindow] = []
    for first in range(0, len(satellites), batch_size):
        batch = satellites[first:first + batch_size]
        r_teme, _ = propagate_grid([satrec for _, _, satrec in batch], times)
        r_itrs = teme_to_itrs(r_teme, times)
        for station in stations:
            elevations = elevation_deg(r_itrs, station)
            for (sat_id, sat_name, _), series in zip(batch, elevations):
                windows.extend(windows_from_elevations(sat_id, sat_name, station, times, series.tolist(), step_seconds))
    return windows
