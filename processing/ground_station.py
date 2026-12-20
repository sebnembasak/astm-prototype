from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Callable, List, Optional, Tuple

import numpy as np
from astropy import units as u
from astropy.coordinates import AltAz, CartesianRepresentation, EarthLocation, ITRS, TEME
from astropy.time import Time

from ground_scheduling_config import DEFAULT_MIN_ELEVATION_DEG, DEFAULT_PASS_SCAN_STEP_SECONDS, \
    DEFAULT_STATION_ALT_KM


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


def elevation_deg(r_km, time_utc: datetime, station: GroundStation) -> float:
    """Topocentric elevation (deg) of a TEME position as seen from ``station``."""
    r_m = [x * 1000.0 for x in r_km]
    t = Time(time_utc.strftime('%Y-%m-%dT%H:%M:%S.%f'), format="isot", scale="utc")
    vec = CartesianRepresentation(r_m * u.m)
    teme_coord = TEME(vec, obstime=t)
    itrs = teme_coord.transform_to(ITRS(obstime=t))

    location = EarthLocation(
        lat=station.lat_deg * u.deg, lon=station.lon_deg * u.deg, height=station.alt_km * u.km
    )
    altaz = itrs.transform_to(AltAz(obstime=t, location=location))
    return float(altaz.alt.to(u.deg).value)


def elevation_deg_batch(rs_km: np.ndarray, times_utc: List[datetime], station: GroundStation) -> np.ndarray:
    """Vectorised :func:`elevation_deg` over all samples of one satellite.

    A single astropy transform amortises its fixed per-call setup cost.
    """
    rs_m = np.asarray(rs_km, dtype=float) * 1000.0
    t = Time(times_utc)
    vec = CartesianRepresentation(rs_m[:, 0] * u.m, rs_m[:, 1] * u.m, rs_m[:, 2] * u.m)
    teme_coord = TEME(vec, obstime=t)
    itrs = teme_coord.transform_to(ITRS(obstime=t))

    location = EarthLocation(
        lat=station.lat_deg * u.deg, lon=station.lon_deg * u.deg, height=station.alt_km * u.km
    )
    altaz = itrs.transform_to(AltAz(obstime=t, location=location))
    return altaz.alt.to(u.deg).value


def elevation_deg_batch_multi(rs_km: np.ndarray, times_utc: List[datetime], station: GroundStation) -> np.ndarray:
    """Vectorised :func:`elevation_deg` for several satellites on a shared time grid.

    Args:
        rs_km: TEME positions with shape ``(n_sat, n_time, 3)``.

    Returns:
        Elevations with shape ``(n_sat, n_time)``.
    """
    rs_m = np.asarray(rs_km, dtype=float) * 1000.0
    t = Time(times_utc)
    vec = CartesianRepresentation(rs_m[:, :, 0] * u.m, rs_m[:, :, 1] * u.m, rs_m[:, :, 2] * u.m)
    teme_coord = TEME(vec, obstime=t)
    itrs = teme_coord.transform_to(ITRS(obstime=t))

    location = EarthLocation(
        lat=station.lat_deg * u.deg, lon=station.lon_deg * u.deg, height=station.alt_km * u.km
    )
    altaz = itrs.transform_to(AltAz(obstime=t, location=location))
    return altaz.alt.to(u.deg).value


def _windows_from_elevations(
        sat_id: int,
        sat_name: str,
        station: GroundStation,
        times: List[datetime],
        elevations: List[float],
        step_seconds: int,
) -> List[PassWindow]:
    """Turn an elevation series into passes.

    AOS and LOS are the upward and downward crossings of the station's minimum
    elevation, linearly interpolated between samples. A pass still in
    progress at the end of the series is discarded.
    """
    windows: List[PassWindow] = []
    in_pass = False
    aos_time: Optional[datetime] = None
    max_elev = -90.0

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
                aos_time = None
                max_elev = -90.0

    return windows


def find_pass_windows(
        sat_id: int,
        sat_name: str,
        satrec,
        station: GroundStation,
        start_utc: datetime,
        end_utc: datetime,
        propagate_func: Callable[[object, datetime], Tuple[np.ndarray, np.ndarray]],
        step_seconds: int = DEFAULT_PASS_SCAN_STEP_SECONDS,
        elevation_func: Callable[[np.ndarray, datetime, GroundStation], float] = elevation_deg,
) -> List[PassWindow]:
    """Passes of one satellite over one station within ``[start_utc, end_utc]``.

    ``propagate_func`` and ``elevation_func`` are injectable so the scan can be
    tested without SGP4 or astropy.
    """
    n_steps = int((end_utc - start_utc).total_seconds() // step_seconds) + 1
    times = [start_utc + timedelta(seconds=i * step_seconds) for i in range(n_steps)]
    rs = [propagate_func(satrec, t)[0] for t in times]

    if elevation_func is elevation_deg:
        elevations = list(elevation_deg_batch(np.array(rs), times, station))
    else:
        elevations = [elevation_func(r, t, station) for r, t in zip(rs, times)]

    return _windows_from_elevations(sat_id, sat_name, station, times, elevations, step_seconds)


def compute_all_pass_windows(
        satellites: List[Tuple[int, str, object]],
        stations: List[GroundStation],
        start_utc: datetime,
        end_utc: datetime,
        propagate_func: Callable[[object, datetime], Tuple[np.ndarray, np.ndarray]],
        step_seconds: int = DEFAULT_PASS_SCAN_STEP_SECONDS,
        elevation_func: Callable[[np.ndarray, datetime, GroundStation], float] = elevation_deg,
) -> List[PassWindow]:
    """Passes of every satellite over every station.

    With the default elevation function all satellites are transformed per
    station in one batched astropy call; an injected function falls back to
    per-satellite scanning.
    """
    if elevation_func is not elevation_deg:
        all_windows: List[PassWindow] = []
        for sat_id, sat_name, satrec in satellites:
            for station in stations:
                all_windows.extend(find_pass_windows(
                    sat_id, sat_name, satrec, station, start_utc, end_utc, propagate_func, step_seconds,
                    elevation_func,
                ))
        return all_windows

    if not satellites:
        return []

    n_steps = int((end_utc - start_utc).total_seconds() // step_seconds) + 1
    times = [start_utc + timedelta(seconds=i * step_seconds) for i in range(n_steps)]

    rs_all = np.array([[propagate_func(satrec, t)[0] for t in times] for _, _, satrec in satellites])

    all_windows: List[PassWindow] = []
    for station in stations:
        elevations_all = elevation_deg_batch_multi(rs_all, times, station)
        for sat_idx, (sat_id, sat_name, _) in enumerate(satellites):
            all_windows.extend(_windows_from_elevations(
                sat_id, sat_name, station, times, elevations_all[sat_idx], step_seconds
            ))
    return all_windows
