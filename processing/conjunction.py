from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Callable, Tuple

import numpy as np
from scipy.optimize import minimize_scalar

MONITORING_THRESHOLD_KM = 75.0
CRITICAL_DISTANCE_KM = 10.0
DOCKING_DISTANCE_KM = 5.0
FORMATION_DISTANCE_KM = 15.0
FORMATION_REL_VELOCITY_KM_S = 0.10

GEO_MEAN_MOTION_MAX_RAD_MIN = 1.5 * 2 * np.pi / 1436.0
GEO_ECCENTRICITY_MAX = 0.01
INACTIVE_NAME_KEYWORDS = ("DEB", "R/B", "ROCKET", "STAGE", "BODY")

EVENT_TYPES = ("COLLISION", "DOCKING", "FORMATION", "GEO_NEIGHBOR")

REFINE_SEARCH_RADIUS_S = 600.0
REFINE_TOLERANCE_S = 0.01
_PROPAGATION_FAILURE_COST = 1e12

PropagateFunc = Callable[[object, datetime], Tuple[np.ndarray, np.ndarray]]


@dataclass
class Conjunction:
    """Result of a pairwise close-approach assessment."""
    sat1: int
    sat2: int
    tca: datetime
    miss_distance_km: float
    rel_velocity_km_s: float
    score: float
    event_type: str = "COLLISION"


def analytic_tca_and_miss(r1, v1, r2, v2) -> Tuple[float, float]:
    """Closest approach of two objects under straight-line relative motion.

    Returns:
        ``(t_star, miss)``: seconds from the state epoch to closest approach
        (negative if it lies in the past) and the miss distance in km.
    """
    r = r2 - r1
    v = v2 - v1
    vv = np.dot(v, v)
    if vv < 1e-12:
        return 0.0, float(np.linalg.norm(r))

    t_star = -np.dot(r, v) / vv
    miss = np.linalg.norm(r + v * t_star)
    return float(t_star), float(miss)


def refine_tca_with_propagator(
        satrec1, satrec2, epoch: datetime, t_est_seconds: float,
        propagate_func: PropagateFunc, search_radius: float = REFINE_SEARCH_RADIUS_S,
) -> Tuple[datetime, float, float]:
    """Refine an estimated TCA by bounded minimisation of the propagated separation.

    Raises:
        RuntimeError: If either object cannot be propagated to the refined TCA.
    """
    def separation_sq(dt_offset: float) -> float:
        t = epoch + timedelta(seconds=t_est_seconds + dt_offset)
        try:
            r1, _ = propagate_func(satrec1, t)
            r2, _ = propagate_func(satrec2, t)
        except RuntimeError:
            return _PROPAGATION_FAILURE_COST
        return float(np.sum((r2 - r1) ** 2))

    res = minimize_scalar(
        separation_sq, bounds=(-search_radius, search_radius), method="bounded",
        options={"xatol": REFINE_TOLERANCE_S},
    )
    tca = epoch + timedelta(seconds=t_est_seconds + res.x)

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


def compute_conjunction_for_pair(
        satrec1, satrec2, ref_epoch: datetime, r1, v1, r2, v2, propagate_func: PropagateFunc,
        analytic_window_sec: float = 7200.0, sat1_name: str = "", sat2_name: str = "",
) -> Conjunction:
    """Assess a candidate pair: analytic filter, SGP4 refinement, scoring and classification.

    Pairs whose linear closest approach lies outside ``analytic_window_sec`` or
    beyond twice the monitoring threshold are returned unrefined with score 0.

    Raises:
        RuntimeError: If refinement cannot propagate the pair to its TCA.
    """
    sat1 = getattr(satrec1, "satnum", -1)
    sat2 = getattr(satrec2, "satnum", -1)
    t_star, miss = analytic_tca_and_miss(r1, v1, r2, v2)

    if abs(t_star) > analytic_window_sec or miss > 2 * MONITORING_THRESHOLD_KM:
        return Conjunction(
            sat1=sat1, sat2=sat2,
            tca=ref_epoch + timedelta(seconds=t_star),
            miss_distance_km=miss,
            rel_velocity_km_s=float(np.linalg.norm(v2 - v1)),
            score=0.0,
        )

    tca, miss_refined, rel_vel = refine_tca_with_propagator(satrec1, satrec2, ref_epoch, t_star, propagate_func)
    event_type = classify_event(
        miss_refined, rel_vel,
        both_geo=is_geostationary(satrec1) and is_geostationary(satrec2),
        either_inactive=is_inactive_object(sat1_name) or is_inactive_object(sat2_name),
    )
    score = 1.0 if event_type == "DOCKING" else distance_score(miss_refined)

    return Conjunction(
        sat1=sat1, sat2=sat2, tca=tca,
        miss_distance_km=miss_refined,
        rel_velocity_km_s=rel_vel,
        score=score,
        event_type=event_type,
    )
