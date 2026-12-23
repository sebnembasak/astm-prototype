"""SGP4 propagation. States are TEME positions in km and velocities in km/s."""

from datetime import datetime
from typing import Sequence, Tuple

import numpy as np
from sgp4.api import Satrec, SatrecArray, jday

from processing.errors import InvalidTleError, PropagationError
from processing.timeutil import as_utc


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


def utc_dt_to_jd(dt: datetime) -> Tuple[float, float]:
    """Split Julian date ``(jd, fraction)`` in UTC, as expected by SGP4."""
    dt = as_utc(dt)
    return jday(dt.year, dt.month, dt.day, dt.hour, dt.minute, dt.second + dt.microsecond * 1e-6)


def tle_age_days(satrec: Satrec, time_utc: datetime) -> float:
    """Days from the TLE epoch to ``time_utc``; negative before the epoch."""
    jd, fraction = utc_dt_to_jd(time_utc)
    return (jd - satrec.jdsatepoch) + (fraction - satrec.jdsatepochF)


def _propagation_error(time_utc: datetime, code: int) -> PropagationError:
    return PropagationError(f"Uydu konumu {time_utc.isoformat()} için hesaplanamadı (SGP4 hata kodu {code}).")


def propagate(satrec: Satrec, time_utc: datetime) -> Tuple[np.ndarray, np.ndarray]:
    """Position and velocity of one satellite at one instant.

    Raises:
        PropagationError: If SGP4 reports an error (e.g. the object has decayed).
    """
    error, r, v = satrec.sgp4(*utc_dt_to_jd(time_utc))
    if error:
        raise _propagation_error(time_utc, error)
    return np.array(r), np.array(v)


def propagate_grid(satrecs: Sequence[Satrec], times_utc: Sequence[datetime]) -> Tuple[np.ndarray, np.ndarray]:
    """Positions and velocities of several satellites on a shared time grid.

    Returns:
        Two arrays with shape ``(n_sat, n_time, 3)``.

    Raises:
        PropagationError: If SGP4 reports an error for any satellite and time.
    """
    jd, fraction = np.array([utc_dt_to_jd(t) for t in times_utc]).T
    errors, r, v = SatrecArray(satrecs).sgp4(jd.copy(), fraction.copy())
    if errors.any():
        sat_idx, time_idx = np.argwhere(errors)[0]
        raise _propagation_error(times_utc[time_idx], errors[sat_idx, time_idx])
    return r, v
