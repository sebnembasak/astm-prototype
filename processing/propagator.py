import math
from datetime import datetime
from typing import List, Tuple

from sgp4.api import Satrec, jday

from processing.errors import InvalidTleError, PropagationError
from processing.timeutil import as_utc

EARTH_MU_KM3_S2 = 398600.4418
EARTH_RADIUS_KM = 6378.137  # WGS84 equatorial radius


def tle_to_satrec(line1: str, line2: str) -> Satrec:
    """Build an SGP4 record from the two TLE lines.

    Raises:
        InvalidTleError: If the lines do not contain a usable orbit.
    """
    satrec = Satrec.twoline2rv(line1 or "", line2 or "")
    # sgp4 accepts malformed lines silently, and Satrec.error is also set for valid ones.
    if not satrec.no_kozai > 0:
        raise InvalidTleError("TLE satırları geçersiz.")
    return satrec


def orbit_params_from_tle(line1: str, line2: str) -> Tuple[float, float]:
    """Mean inclination (deg) and mean altitude (km) read from a TLE without propagation.

    Altitude is the semi-major axis from Kepler's third law minus the Earth
    radius, so it is only meaningful for near-circular orbits; it is intended
    for coarse orbit-band filtering.
    """
    sat = tle_to_satrec(line1, line2)
    inclination_deg = math.degrees(sat.inclo)
    mean_motion_rad_s = sat.no_kozai / 60.0
    semi_major_axis_km = (EARTH_MU_KM3_S2 / mean_motion_rad_s ** 2) ** (1.0 / 3.0)
    return inclination_deg, semi_major_axis_km - EARTH_RADIUS_KM


def utc_dt_to_jd(dt: datetime) -> Tuple[float, float]:
    """Split Julian date ``(jd, fraction)`` in UTC, as expected by SGP4."""
    dt = as_utc(dt)
    return jday(dt.year, dt.month, dt.day, dt.hour, dt.minute, dt.second + dt.microsecond * 1e-6)


def propagate_satrec(sat: Satrec, times_utc: List[datetime]):
    """Propagate a satellite to each UTC time.

    Returns:
        One ``{"time", "r_km", "v_km_s"}`` dict per time, with TEME position
        (km) and velocity (km/s).

    Raises:
        PropagationError: If SGP4 reports an error (e.g. the object has decayed).
    """
    results = []
    for t in times_utc:
        jd, fr = utc_dt_to_jd(t)
        e, r, v = sat.sgp4(jd, fr)
        if e != 0:
            raise PropagationError(f"Uydu konumu {t.isoformat()} için hesaplanamadı (SGP4 hata kodu {e}).")
        results.append({"time": t, "r_km": r, "v_km_s": v})
    return results
