from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Callable, Tuple

import numpy as np
from scipy.optimize import minimize_scalar

# TLE positions are accurate to about 1 km, so larger thresholds mostly add noise.
MONITORING_THRESHOLD_KM = 5.0
CRITICAL_DISTANCE_KM = 1.0
DOCKING_DISTANCE_KM = 5.0
FORMATION_DISTANCE_KM = 15.0
FORMATION_REL_VELOCITY_KM_S = 0.10

GEO_MEAN_MOTION_MAX_RAD_MIN = 1.5 * 2 * np.pi / 1436.0
GEO_ECCENTRICITY_MAX = 0.01
INACTIVE_NAME_KEYWORDS = ("DEB", "R/B", "ROCKET", "STAGE", "BODY")

EVENT_TYPES = ("COLLISION", "DOCKING", "FORMATION", "GEO_NEIGHBOR")

REFINE_SEARCH_RADIUS_S = 60.0
REFINE_TOLERANCE_S = 0.01
_PROPAGATION_FAILURE_COST = 1e12

PropagateFunc = Callable[[object, datetime], Tuple[np.ndarray, np.ndarray]]


@dataclass
class Conjunction:
    """Result of a pairwise close-approach assessment."""
    tca: datetime
    miss_distance_km: float
    rel_velocity_km_s: float
    score: float
    event_type: str


def refine_tca(
        satrec1, satrec2, epoch: datetime, estimate_s: float, window_s: float, propagate_func: PropagateFunc,
) -> Tuple[datetime, float, float]:
    """Refine an estimated TCA by bounded minimisation of the propagated separation.

    The search stays within ``[epoch, epoch + window_s]``.

    Returns:
        TCA, miss distance (km) and relative speed (km/s).

    Raises:
        RuntimeError: If either object cannot be propagated to the refined TCA.
    """
    def separation_sq(offset_s: float) -> float:
        t = epoch + timedelta(seconds=offset_s)
        try:
            r1, _ = propagate_func(satrec1, t)
            r2, _ = propagate_func(satrec2, t)
        except RuntimeError:
            return _PROPAGATION_FAILURE_COST
        return float(np.sum((r2 - r1) ** 2))

    bounds = (max(0.0, estimate_s - REFINE_SEARCH_RADIUS_S), min(window_s, estimate_s + REFINE_SEARCH_RADIUS_S))
    res = minimize_scalar(separation_sq, bounds=bounds, method="bounded", options={"xatol": REFINE_TOLERANCE_S})
    tca = epoch + timedelta(seconds=float(res.x))

    r1, v1 = propagate_func(satrec1, tca)
    r2, v2 = propagate_func(satrec2, tca)
    return tca, float(np.linalg.norm(r2 - r1)), float(np.linalg.norm(v2 - v1))


def distance_score(miss_km: float) -> float:
    """Linear risk score: 1.0 at or below the critical distance, 0.0 beyond monitoring range."""
    if miss_km <= CRITICAL_DISTANCE_KM:
        return 1.0
    if miss_km > MONITORING_THRESHOLD_KM:
        return 0.0
    return (MONITORING_THRESHOLD_KM - miss_km) / (MONITORING_THRESHOLD_KM - CRITICAL_DISTANCE_KM)


def is_geostationary(satrec) -> bool:
    """Near-circular orbit with a period close to one sidereal day."""
    return float(satrec.no_kozai) < GEO_MEAN_MOTION_MAX_RAD_MIN and float(satrec.ecco) < GEO_ECCENTRICITY_MAX


def is_inactive_object(name: str) -> bool:
    """Debris or launch hardware, identified by catalogue naming conventions."""
    upper = name.upper()
    return any(keyword in upper for keyword in INACTIVE_NAME_KEYWORDS)


def classify_event(
        miss_km: float, rel_velocity_km_s: float, both_geo: bool, either_inactive: bool,
) -> str:
    """Classify a refined close approach.

    Low relative velocity separates coordinated proximity from crossing
    encounters: ``DOCKING`` within 5 km, ``FORMATION`` within 15 km.
    A formation-like approach involving debris or a rocket body cannot be
    coordinated and stays ``COLLISION``; one between two GEO objects is a
    slot neighbourhood (``GEO_NEIGHBOR``).
    """
    slow = rel_velocity_km_s < FORMATION_REL_VELOCITY_KM_S
    if slow and miss_km < DOCKING_DISTANCE_KM:
        return "DOCKING"
    if slow and miss_km < FORMATION_DISTANCE_KM and not either_inactive:
        return "GEO_NEIGHBOR" if both_geo else "FORMATION"
    return "COLLISION"


def assess_pair(
        satrec1, satrec2, epoch: datetime, estimate_s: float, window_s: float, propagate_func: PropagateFunc,
        sat1_name: str = "", sat2_name: str = "",
) -> Conjunction:
    """Refine a candidate pair from the broad phase, then classify and score it.

    Raises:
        RuntimeError: If the pair cannot be propagated to its TCA.
    """
    tca, miss_km, rel_velocity = refine_tca(satrec1, satrec2, epoch, estimate_s, window_s, propagate_func)
    event_type = classify_event(
        miss_km, rel_velocity,
        both_geo=is_geostationary(satrec1) and is_geostationary(satrec2),
        either_inactive=is_inactive_object(sat1_name) or is_inactive_object(sat2_name),
    )
    return Conjunction(
        tca=tca,
        miss_distance_km=miss_km,
        rel_velocity_km_s=rel_velocity,
        score=1.0 if event_type == "DOCKING" else distance_score(miss_km),
        event_type=event_type,
    )
