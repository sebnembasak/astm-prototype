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


def tle_position_covariance(r_km: np.ndarray, v_km_s: np.ndarray, age_days: float) -> np.ndarray:
    """Assumed 3x3 position covariance (km^2) of a TLE state, in the frame of the state."""
    radius = np.linalg.norm(r_km)
    radial = r_km / radius
    normal = np.cross(r_km, v_km_s)
    normal = normal / np.linalg.norm(normal)
    axes = np.array([radial, np.cross(normal, radial), normal])

    along_track = ALONG_TRACK_ERROR_LOW_ORBIT_KM if radius < LOW_ORBIT_RADIUS_KM else ALONG_TRACK_ERROR_KM
    sigmas = np.array([
        at_epoch + per_day * abs(age_days)
        for at_epoch, per_day in (RADIAL_ERROR_KM, along_track, CROSS_TRACK_ERROR_KM)
    ])
    return axes.T @ np.diag(sigmas ** 2) @ axes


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
    direction = dv_km_s / np.linalg.norm(dv_km_s)
    # The last two right singular vectors span the plane perpendicular to the direction.
    plane = np.linalg.svd(direction[np.newaxis])[2][1:]
    miss = plane @ dr_km
    projected = plane @ covariance_km2 @ plane.T

    distance_sq = float(miss @ np.linalg.solve(projected, miss))
    size = radius_km ** 2 / math.sqrt(np.linalg.det(projected))
    return math.exp(-distance_sq / 2) * -math.expm1(-size / 2)
