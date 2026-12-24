"""Collision probability of a short encounter, with covariances assumed from TLE age."""

import math

import numpy as np

from processing.orbital_elements import EARTH_RADIUS_KM

# Sum of the two object radii. TLEs carry no size, so one value is assumed for every pair.
COMBINED_RADIUS_KM = 0.020

# One-sigma TLE position error as (at epoch, growth per day) in km. The growth follows the
# 68th percentile difference between archived TLEs of the same object, up to three days apart.
RADIAL_ERROR_KM = (0.10, 0.05)
CROSS_TRACK_ERROR_KM = (0.10, 0.08)
ALONG_TRACK_ERROR_KM = (0.30, 0.15)
ALONG_TRACK_ERROR_LOW_ORBIT_KM = (0.30, 1.20)  # Drag dominates below the limit.
LOW_ORBIT_RADIUS_KM = EARTH_RADIUS_KM + 600.0


def rtn_axes(r_km: np.ndarray, v_km_s: np.ndarray) -> np.ndarray:
    """Radial, along-track and cross-track unit vectors, as matrix rows."""
    radial = r_km / np.linalg.norm(r_km)
    normal = np.cross(r_km, v_km_s)
    normal = normal / np.linalg.norm(normal)
    return np.array([radial, np.cross(normal, radial), normal])


def tle_position_sigmas(r_km: np.ndarray, age_days: float) -> np.ndarray:
    """Assumed one-sigma TLE position errors (km): radial, along-track, cross-track."""
    low_orbit = np.linalg.norm(r_km) < LOW_ORBIT_RADIUS_KM
    along_track = ALONG_TRACK_ERROR_LOW_ORBIT_KM if low_orbit else ALONG_TRACK_ERROR_KM
    return np.array([
        at_epoch + per_day * abs(age_days)
        for at_epoch, per_day in (RADIAL_ERROR_KM, along_track, CROSS_TRACK_ERROR_KM)
    ])


def tle_position_covariance(r_km: np.ndarray, v_km_s: np.ndarray, age_days: float) -> np.ndarray:
    """Assumed 3x3 position covariance (km^2) of a TLE state, in the frame of the state."""
    axes = rtn_axes(r_km, v_km_s)
    return axes.T @ np.diag(tle_position_sigmas(r_km, age_days) ** 2) @ axes


def encounter_plane(dv_km_s: np.ndarray) -> np.ndarray:
    """Two unit vectors perpendicular to the relative velocity, as matrix rows."""
    direction = dv_km_s / np.linalg.norm(dv_km_s)
    # The last two right singular vectors span the plane perpendicular to the direction.
    return np.linalg.svd(direction[np.newaxis])[2][1:]


def collision_probability(
        dr_km: np.ndarray, dv_km_s: np.ndarray, covariance_km2: np.ndarray, radius_km: float = COMBINED_RADIUS_KM,
) -> float:
    """Probability that two objects pass within ``radius_km`` of each other.

    First term of Chan's series: the combined covariance is projected onto the
    plane perpendicular to the relative velocity. It assumes a fast encounter
    (straight relative motion) and a radius well below the position error.

    Args:
        dr_km: Relative position at the closest approach.
        dv_km_s: Relative velocity at the closest approach.
        covariance_km2: Sum of both position covariances.
    """
    plane = encounter_plane(dv_km_s)
    miss = plane @ dr_km
    projected = plane @ covariance_km2 @ plane.T

    distance_sq = float(miss @ np.linalg.solve(projected, miss))
    return math.exp(-distance_sq / 2) * _direct_hit_probability(projected, radius_km)


def miss_distance_sigma(dr_km: np.ndarray, covariance_km2: np.ndarray) -> float:
    """One-sigma error (km) of the relative position along the predicted miss vector.

    A miss vector of zero length has no direction; the largest error is returned then.
    """
    miss_km = np.linalg.norm(dr_km)
    if miss_km == 0:
        return math.sqrt(np.linalg.eigvalsh(covariance_km2)[-1])
    direction = dr_km / miss_km
    return math.sqrt(direction @ covariance_km2 @ direction)


def distance_for_probability(
        directions: np.ndarray, projected_km2: np.ndarray, probability: float, radius_km: float = COMBINED_RADIUS_KM,
) -> np.ndarray:
    """Miss distance (km) at which the collision probability drops to ``probability``.

    Args:
        directions: Unit vectors in the encounter plane, shape ``(2, n)``.
        projected_km2: Combined 2x2 covariance in the encounter plane.
        probability: Collision probability to reach.
    """
    ratio = _direct_hit_probability(projected_km2, radius_km) / probability
    if ratio <= 1.0:
        return np.zeros(directions.shape[1])
    per_km_sq = np.sum(directions * np.linalg.solve(projected_km2, directions), axis=0)
    return np.sqrt(2.0 * math.log(ratio) / per_km_sq)


def _direct_hit_probability(projected_km2: np.ndarray, radius_km: float) -> float:
    return -math.expm1(-radius_km ** 2 / math.sqrt(np.linalg.det(projected_km2)) / 2)
