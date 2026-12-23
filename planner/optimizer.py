"""Smallest impulsive burn that makes a fast encounter safe."""

import math
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Tuple

import numpy as np

from processing.collision_probability import (
    collision_probability,
    distance_for_probability,
    encounter_plane,
    rtn_axes,
)
from processing.conjunction import PropagateFunc, StateVector, combined_covariance, refine_tca
from processing.orbital_elements import EARTH_MU_KM3_S2

BURN_TIME_STEP_S = 60.0
# A miss distance alone is not enough: the cheapest burn moves the crossing along
# the track, where the position is least certain and the probability barely drops.
TARGET_PROBABILITY = 1e-5
# Time kept free before the encounter, to confirm the new orbit.
MIN_BURN_LEAD_S = 600.0
TCA_SEARCH_WINDOW_S = 120.0

_DERIVATIVE_STEP_KM_S = 1e-3
_KEPLER_TOLERANCE_RAD = 1e-12
_KEPLER_MAX_ITERATIONS = 50
_ANGLES_RAD = np.linspace(0.0, 2 * np.pi, 3600, endpoint=False)
_MISS_DIRECTIONS = np.stack([np.cos(_ANGLES_RAD), np.sin(_ANGLES_RAD)])


@dataclass
class ManeuverProposal:
    """Avoidance burn and the encounter before and after it."""
    burn_time: datetime
    dv_rtn_km_s: np.ndarray  # Radial, along-track and cross-track, in the orbit frame at the burn.
    tca: datetime
    miss_distance_km: float
    probability_before: float
    probability_after: float

    @property
    def dv_km_s(self) -> float:
        return float(np.linalg.norm(self.dv_rtn_km_s))


def kepler_position(r_km: np.ndarray, v_km_s: np.ndarray, dt_s: float) -> np.ndarray:
    """Two-body positions after ``dt_s`` on elliptical orbits, for states of shape ``(n, 3)``."""
    radius = np.linalg.norm(r_km, axis=1)
    semi_major = 1.0 / (2.0 / radius - np.sum(v_km_s ** 2, axis=1) / EARTH_MU_KM3_S2)
    mean_motion = np.sqrt(EARTH_MU_KM3_S2 / semi_major ** 3)
    e_cos = 1.0 - radius / semi_major
    e_sin = np.sum(r_km * v_km_s, axis=1) / np.sqrt(EARTH_MU_KM3_S2 * semi_major)

    # Newton iteration on the change in eccentric anomaly.
    mean_change = mean_motion * dt_s
    change = mean_change.copy()
    for _ in range(_KEPLER_MAX_ITERATIONS):
        residual = change - e_cos * np.sin(change) + e_sin * (1.0 - np.cos(change)) - mean_change
        step = residual / (1.0 - e_cos * np.cos(change) + e_sin * np.sin(change))
        change -= step
        if np.abs(step).max() < _KEPLER_TOLERANCE_RAD:
            break

    f = 1.0 - semi_major / radius * (1.0 - np.cos(change))
    g = dt_s - (change - np.sin(change)) / mean_motion
    return f[:, np.newaxis] * r_km + g[:, np.newaxis] * v_km_s


def burn_displacement_matrix(r_km: np.ndarray, v_km_s: np.ndarray, dt_s: float) -> np.ndarray:
    """Displacement (km) after ``dt_s`` per km/s of burn along each inertial axis, as a 3x3 matrix.

    Only this difference is two-body; absolute positions stay with SGP4.
    """
    steps = np.vstack([np.eye(3), -np.eye(3)]) * _DERIVATIVE_STEP_KM_S
    positions = kepler_position(np.tile(r_km, (6, 1)), v_km_s + steps, dt_s)
    return (positions[:3] - positions[3:]).T / (2 * _DERIVATIVE_STEP_KM_S)


def minimal_burn(miss_km: np.ndarray, response: np.ndarray, safe_distances_km: np.ndarray) -> np.ndarray:
    """Smallest burn that moves the crossing point out of the unsafe region.

    Args:
        miss_km: Relative position in the encounter plane without a burn.
        response: 2x3 change of that position per unit of burn.
        safe_distances_km: Required distance along each of ``_MISS_DIRECTIONS``.
    """
    targets = safe_distances_km * _MISS_DIRECTIONS
    burns = np.linalg.pinv(response) @ (targets - miss_km[:, np.newaxis])
    return burns[:, np.argmin(np.linalg.norm(burns, axis=0))]


def plan_avoidance_burn(
        satrec_own, satrec_other, tca_estimate: datetime, earliest_burn: datetime,
        propagate_func: PropagateFunc, target_miss_km: float,
) -> ManeuverProposal:
    """Least delta-v that reaches both ``target_miss_km`` and ``TARGET_PROBABILITY``.

    The encounter is searched again after the burn, because an along-track
    displacement also moves the time of closest approach.

    Args:
        satrec_own: Satellite performing the burn.
        satrec_other: The other object.
        tca_estimate: Closest approach without a burn, accurate to a minute.
        earliest_burn: At least ``MIN_BURN_LEAD_S`` before the closest approach.
        propagate_func: Returns the state of a satellite at a given time.
        target_miss_km: Required miss distance.

    Raises:
        RuntimeError: If either object cannot be propagated.
    """
    search_start = tca_estimate - timedelta(seconds=TCA_SEARCH_WINDOW_S / 2)

    def closest_approach(own_propagate: PropagateFunc) -> Tuple[datetime, StateVector, StateVector]:
        return refine_tca(
            satrec_own, satrec_other, search_start, TCA_SEARCH_WINDOW_S / 2, TCA_SEARCH_WINDOW_S,
            lambda satrec, t: own_propagate(satrec, t) if satrec is satrec_own else propagate_func(satrec, t),
        )

    tca, own, other = closest_approach(propagate_func)
    miss, rel_velocity = other[0] - own[0], other[1] - own[1]
    covariance = combined_covariance(satrec_own, satrec_other, tca, own, other)
    before = collision_probability(miss, rel_velocity, covariance)
    if np.linalg.norm(miss) >= target_miss_km and before <= TARGET_PROBABILITY:
        return ManeuverProposal(earliest_burn, np.zeros(3), tca, float(np.linalg.norm(miss)), before, before)

    plane = encounter_plane(rel_velocity)
    safe_distances = np.maximum(
        target_miss_km, distance_for_probability(_MISS_DIRECTIONS, plane @ covariance @ plane.T, TARGET_PROBABILITY),
    )
    options = []
    steps = math.floor(((tca - earliest_burn).total_seconds() - MIN_BURN_LEAD_S) / BURN_TIME_STEP_S)
    for step in range(max(steps, 0) + 1):
        burn_time = earliest_burn + timedelta(seconds=step * BURN_TIME_STEP_S)
        state = propagate_func(satrec_own, burn_time)
        displacement = burn_displacement_matrix(*state, (tca - burn_time).total_seconds())
        options.append((burn_time, state, minimal_burn(plane @ miss, -plane @ displacement, safe_distances)))
    burn_time, state, dv = min(options, key=lambda option: np.linalg.norm(option[2]))

    def propagate_after_burn(satrec, t: datetime) -> StateVector:
        r, v = propagate_func(satrec, t)
        # The burn is about 1 m/s against 7 km/s, so the velocity change is neglected.
        return r + burn_displacement_matrix(*state, (t - burn_time).total_seconds()) @ dv, v

    new_tca, own, other = closest_approach(propagate_after_burn)
    miss = other[0] - own[0]
    return ManeuverProposal(
        burn_time=burn_time,
        dv_rtn_km_s=rtn_axes(*state) @ dv,
        tca=new_tca,
        miss_distance_km=float(np.linalg.norm(miss)),
        probability_before=before,
        probability_after=collision_probability(miss, other[1] - own[1], covariance),
    )
