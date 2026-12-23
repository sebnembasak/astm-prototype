"""Rough orbital lifetime from atmospheric drag."""

import logging
import math
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

from processing.propagator import tle_to_satrec
from processing.timeutil import parse_utc

logger = logging.getLogger(__name__)

# (base altitude km, density at base kg/m^3, scale height km); Vallado, Table 8-4.
ATMOSPHERE_LAYERS: List[Tuple[float, float, float]] = [
    (150,  2.07e-9,  22.5),
    (200,  2.79e-10, 29.7),
    (250,  5.46e-11, 36.7),
    (300,  1.92e-11, 42.7),
    (350,  8.65e-12, 47.7),
    (400,  4.17e-12, 52.1),
    (450,  2.05e-12, 54.1),
    (500,  1.00e-12, 55.8),
    (600,  2.54e-13, 60.7),
    (700,  7.21e-14, 65.2),
    (800,  2.25e-14, 72.1),
    (900,  8.22e-15, 80.0),
    (1000, 3.56e-15, 90.0),
]

# Calibration anchor: B* = 1e-4 1/Re at 400 km gives roughly one year of lifetime
# under mid solar activity; lifetime is scaled as 1 / (B* * rho(h)) from this point.
_T_CAL_DAYS = 365.0
_BSTAR_CAL = 1.0e-4
_RHO_CAL_KG_M3 = 4.17e-12  # Density at 400 km.


def atmospheric_density_kg_m3(h_km: float) -> float:
    """Piecewise-exponential atmospheric density in kg/m^3."""
    layer = ATMOSPHERE_LAYERS[0]
    for entry in ATMOSPHERE_LAYERS:
        if entry[0] <= h_km:
            layer = entry
        else:
            break
    base_km, base_density, scale_height_km = layer
    return base_density * math.exp(-(h_km - base_km) / scale_height_km)


def estimate_lifetime_days(bstar_1_per_re: float, altitude_km: float) -> float:
    """Order-of-magnitude remaining lifetime in days.

    For a circular orbit dh/dt is proportional to B* * rho(h); the calibration
    anchor fixes the constant. Returns ``inf`` when B* is not positive or the
    altitude is outside the density table's useful range.
    """
    if bstar_1_per_re <= 0 or altitude_km > 1200 or altitude_km < 0:
        return math.inf

    density = atmospheric_density_kg_m3(altitude_km)
    return _T_CAL_DAYS * (_RHO_CAL_KG_M3 / density) * (_BSTAR_CAL / bstar_1_per_re)


def project_bstar(history: List[Dict[str, Any]], now_utc: datetime) -> Tuple[Optional[float], int, str]:
    """Project B* to ``now_utc`` from a linear fit over the archived TLEs of one satellite.

    A rising trend yields a shorter, more conservative lifetime than the latest
    snapshot. The projection is clipped to ``[1e-7, 2 * mean]`` to bound
    extrapolation noise.

    Returns:
        ``(projected_bstar, valid_points, source)``; ``source`` is ``"regression"``
        with at least three valid points, otherwise ``"snapshot"`` and B* is ``None``.
    """
    if not history:
        return None, 0, "snapshot"

    ref_epoch = parse_utc(history[0]["epoch"])

    xs: List[float] = []
    ys: List[float] = []
    for row in history:
        try:
            bstar = float(tle_to_satrec(row["line1"], row["line2"]).bstar)
            if bstar <= 0:
                continue
            xs.append((parse_utc(row["epoch"]) - ref_epoch).total_seconds() / 86400.0)
            ys.append(bstar)
        except ValueError as exc:
            logger.warning("Skipped a history entry of NORAD %s: %s", row["norad_id"], exc)

    if len(xs) < 3:
        return None, len(xs), "snapshot"

    xs_arr = np.array(xs, dtype=float)
    ys_arr = np.array(ys, dtype=float)
    coeffs = np.polyfit(xs_arr, ys_arr, 1)

    days_to_now = (now_utc - ref_epoch).total_seconds() / 86400.0
    projected = float(np.polyval(coeffs, days_to_now))

    hist_mean = float(np.mean(ys_arr))
    projected = max(1e-7, min(projected, 2.0 * hist_mean))

    return projected, len(xs), "regression"
