"""Rough orbital lifetime from atmospheric drag."""

import logging
import math
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

from processing.propagator import tle_to_satrec
from processing.timeutil import parse_utc

logger = logging.getLogger(__name__)

# (base altitude km, density at base kg/m^3, scale height km); Vallado, 4th ed., Table 8-4.
ATMOSPHERE_LAYERS: List[Tuple[float, float, float]] = [
    (150, 2.070e-9, 22.523),
    (180, 5.464e-10, 29.740),
    (200, 2.789e-10, 37.105),
    (250, 7.248e-11, 45.546),
    (300, 2.418e-11, 53.628),
    (350, 9.518e-12, 53.298),
    (400, 3.725e-12, 58.515),
    (450, 1.585e-12, 60.828),
    (500, 6.967e-13, 63.822),
    (600, 1.454e-13, 71.835),
    (700, 3.614e-14, 88.667),
    (800, 1.170e-14, 124.64),
    (900, 5.245e-15, 181.05),
    (1000, 3.019e-15, 268.00),
]

# Calibration anchor: B* = 1e-4 1/Re at 400 km gives roughly one year of lifetime
# under mid solar activity; lifetime is scaled as 1 / (B* * rho(h)) from this point.
_T_CAL_DAYS = 365.0
_BSTAR_CAL = 1.0e-4
_RHO_CAL_KG_M3 = 3.725e-12  # Density at 400 km.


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
