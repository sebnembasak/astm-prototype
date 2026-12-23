from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import numpy as np
import pytest

from planner.optimizer import TARGET_PROBABILITY, kepler_position, plan_avoidance_burn
from processing.collision_probability import rtn_axes
from processing.orbital_elements import EARTH_MU_KM3_S2
from processing.propagator import utc_dt_to_jd

TCA = datetime(2026, 1, 1, tzinfo=timezone.utc)
RADIUS_KM = 7100.0
SPEED_KM_S = float(np.sqrt(EARTH_MU_KM3_S2 / RADIUS_KM))


@dataclass
class TwoBodySatellite:
    """Satellite on a two-body orbit, given by its state at the TCA."""
    r: np.ndarray
    v: np.ndarray
    jdsatepoch: float = utc_dt_to_jd(TCA)[0]
    jdsatepochF: float = utc_dt_to_jd(TCA)[1]


def propagate(satellite, t):
    def position(offset_s):
        return kepler_position(satellite.r[np.newaxis], satellite.v[np.newaxis], offset_s)[0]
    dt = (t - TCA).total_seconds()
    return position(dt), (position(dt + 0.5) - position(dt - 0.5))


def crossing_pair(miss_km):
    own = TwoBodySatellite(np.array([RADIUS_KM, 0, 0]), np.array([0, SPEED_KM_S, 0]))
    other = TwoBodySatellite(np.array([RADIUS_KM + miss_km, 0, 0]), np.array([0, 0, SPEED_KM_S]))
    return own, other


def test_burn_reaches_the_target_when_the_encounter_is_flown_again():
    own, other = crossing_pair(miss_km=0.1)

    plan = plan_avoidance_burn(own, other, TCA, TCA - timedelta(hours=2), propagate, target_miss_km=2.0)

    r, v = propagate(own, plan.burn_time)
    v = v + rtn_axes(r, v).T @ plan.dv_rtn_km_s
    offsets = np.arange(-2, 2, 0.01)
    burn_to_tca = (TCA - plan.burn_time).total_seconds()
    separations = [
        np.linalg.norm(
            kepler_position(r[np.newaxis], v[np.newaxis], burn_to_tca + dt)[0]
            - propagate(other, TCA + timedelta(seconds=dt))[0]
        ) for dt in offsets
    ]
    assert min(separations) == pytest.approx(plan.miss_distance_km, abs=0.02)
    assert plan.miss_distance_km >= 1.98
    assert plan.probability_after <= TARGET_PROBABILITY * 1.02 < plan.probability_before
    assert 0 < plan.dv_km_s < 1e-3


def test_no_burn_is_planned_for_a_safe_encounter():
    own, other = crossing_pair(miss_km=4.0)

    plan = plan_avoidance_burn(own, other, TCA, TCA - timedelta(hours=2), propagate, target_miss_km=2.0)

    assert plan.dv_km_s == 0.0
    assert plan.miss_distance_km == pytest.approx(4.0, abs=0.01)
