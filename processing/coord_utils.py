"""Conversions from the TEME frame of SGP4 to other frames.

Unless noted otherwise, positions are arrays with shape ``(..., n_time, 3)`` in km that share one time grid.
"""

from datetime import datetime
from typing import Sequence, Tuple

import numpy as np
from astropy import units as u
from astropy.coordinates import (
    GCRS,
    ITRS,
    TEME,
    CartesianDifferential,
    CartesianRepresentation,
    EarthLocation,
)
from astropy.time import Time


def teme_to_itrs(r_teme_km: np.ndarray, times_utc: Sequence[datetime]) -> np.ndarray:
    """Earth-fixed (ITRS) positions in km, in the shape of the input."""
    # The rotation depends on the time alone, so the three axes are transformed instead of every position.
    axes = np.broadcast_to(np.eye(3)[:, np.newaxis], (3, len(times_utc), 3))
    obstime = Time(times_utc)
    teme = TEME(CartesianRepresentation(axes, unit=u.km, xyz_axis=-1), obstime=obstime)
    rotated_axes = teme.transform_to(ITRS(obstime=obstime)).cartesian.get_xyz(xyz_axis=-1).to_value(u.km)
    return np.einsum("...ti,itj->...tj", r_teme_km, rotated_axes)


def teme_to_gcrf(r_teme_km: np.ndarray, v_teme_km_s: np.ndarray, time_utc: datetime) -> Tuple[np.ndarray, np.ndarray]:
    """Position and velocity of one state in the inertial GCRF frame."""
    obstime = Time(time_utc)
    velocity = CartesianDifferential(v_teme_km_s, unit=u.km / u.s)
    teme = TEME(CartesianRepresentation(r_teme_km, unit=u.km, differentials=velocity), obstime=obstime)
    gcrf = teme.transform_to(GCRS(obstime=obstime)).cartesian
    return gcrf.xyz.to_value(u.km), gcrf.differentials["s"].d_xyz.to_value(u.km / u.s)


def teme_to_geodetic(
        r_teme_km: np.ndarray, times_utc: Sequence[datetime],
) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Geodetic WGS84 latitude, longitude (deg) and height (km).

    Longitude is wrapped to [-180, 180) so ground tracks break at the
    antimeridian rather than at 0/360.
    """
    x, y, z = np.moveaxis(teme_to_itrs(r_teme_km, times_utc), -1, 0) * u.km
    geodetic = EarthLocation.from_geocentric(x, y, z).to_geodetic()
    return (
        geodetic.lat.to_value(u.deg),
        geodetic.lon.wrap_at(180 * u.deg).to_value(u.deg),
        geodetic.height.to_value(u.km),
    )
