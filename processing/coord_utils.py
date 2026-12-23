"""Conversions from the TEME frame of SGP4 to Earth-fixed coordinates.

Positions are arrays with shape ``(..., n_time, 3)`` in km that share one time grid.
"""

from datetime import datetime
from typing import Sequence, Tuple

import numpy as np
from astropy import units as u
from astropy.coordinates import ITRS, TEME, CartesianRepresentation, EarthLocation
from astropy.time import Time


def teme_to_itrs(r_teme_km: np.ndarray, times_utc: Sequence[datetime]) -> np.ndarray:
    """Earth-fixed (ITRS) positions in km, in the shape of the input."""
    obstime = Time(times_utc)
    teme = TEME(CartesianRepresentation(r_teme_km, unit=u.km, xyz_axis=-1), obstime=obstime)
    return teme.transform_to(ITRS(obstime=obstime)).cartesian.get_xyz(xyz_axis=-1).to_value(u.km)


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
