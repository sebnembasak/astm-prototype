from dataclasses import dataclass
from datetime import datetime, timezone

import numpy as np
import pytest

from processing.conjunction import (
    analytic_tca_and_miss,
    classify_event,
    compute_conjunction_for_pair,
    distance_score,
    is_geostationary,
    is_inactive_object,
    refine_tca_with_propagator,
)

EPOCH = datetime(2026, 1, 1, tzinfo=timezone.utc)
LEO_MEAN_MOTION_RAD_MIN = 15.5 * 2 * np.pi / 1440.0
GEO_MEAN_MOTION_RAD_MIN = 1.0027 * 2 * np.pi / 1440.0


@dataclass
class FakeSatrec:
    """Straight-line motion stand-in exposing the Satrec attributes the module reads."""
    r0: np.ndarray
    v0: np.ndarray
    t0: datetime = EPOCH
    satnum: int = 0
    no_kozai: float = LEO_MEAN_MOTION_RAD_MIN
    ecco: float = 0.0005


def make_satrec(r0, v0, **kwargs) -> FakeSatrec:
    return FakeSatrec(np.array(r0, dtype=float), np.array(v0, dtype=float), **kwargs)


def linear_propagate(satrec: FakeSatrec, t: datetime):
    dt = (t - satrec.t0).total_seconds()
    return satrec.r0 + satrec.v0 * dt, satrec.v0


def failing_propagate(*_args, **_kwargs):
    raise RuntimeError("SGP4 error code 6")


def assess(sat1: FakeSatrec, sat2: FakeSatrec, propagate=linear_propagate, **kwargs):
    return compute_conjunction_for_pair(sat1, sat2, EPOCH, sat1.r0, sat1.v0, sat2.r0, sat2.v0, propagate, **kwargs)


class TestAnalyticTcaAndMiss:
    def test_head_on_collision_course(self):
        t_star, miss = analytic_tca_and_miss(np.zeros(3), np.zeros(3), np.array([100.0, 0, 0]), np.array([-10.0, 0, 0]))
        assert t_star == pytest.approx(10.0)
        assert miss == pytest.approx(0.0, abs=1e-9)

    def test_zero_relative_velocity_returns_current_distance(self):
        v = np.array([5.0, 0, 0])
        t_star, miss = analytic_tca_and_miss(np.zeros(3), v, np.array([50.0, 0, 0]), v)
        assert t_star == 0.0
        assert miss == pytest.approx(50.0)

    def test_receding_objects_have_closest_approach_in_the_past(self):
        t_star, miss = analytic_tca_and_miss(np.zeros(3), np.zeros(3), np.array([10.0, 0, 0]), np.array([10.0, 0, 0]))
        assert t_star == pytest.approx(-1.0)
        assert miss == pytest.approx(0.0, abs=1e-9)

    def test_perpendicular_motion_keeps_initial_distance(self):
        t_star, miss = analytic_tca_and_miss(np.zeros(3), np.zeros(3), np.array([1000.0, 0, 0]), np.array([0, 1.0, 0]))
        assert t_star == pytest.approx(0.0)
        assert miss == pytest.approx(1000.0)


class TestRefineTcaWithPropagator:
    def test_matches_analytic_result_for_linear_motion(self):
        sat1 = make_satrec([0, 0, 0], [0, 0, 0])
        sat2 = make_satrec([100, 0, 0], [-10, 0, 0])

        tca, miss, rel_vel = refine_tca_with_propagator(sat1, sat2, EPOCH, 10.0, linear_propagate)

        assert (tca - EPOCH).total_seconds() == pytest.approx(10.0, abs=0.02)
        assert miss == pytest.approx(0.0, abs=1e-6)
        assert rel_vel == pytest.approx(10.0)

    def test_propagation_failure_at_tca_raises(self):
        sat1 = make_satrec([0, 0, 0], [0, 0, 0])
        sat2 = make_satrec([1, 0, 0], [0, 0, 0])

        with pytest.raises(RuntimeError):
            refine_tca_with_propagator(sat1, sat2, EPOCH, 5.0, failing_propagate)


class TestDistanceScore:
    @pytest.mark.parametrize("miss_km, expected", [
        (0.0, 1.0), (10.0, 1.0), (42.5, 0.5), (75.0, 0.0), (75.1, 0.0), (500.0, 0.0),
    ])
    def test_linear_between_critical_and_monitoring_thresholds(self, miss_km, expected):
        assert distance_score(miss_km) == pytest.approx(expected)


class TestObjectPredicates:
    def test_geostationary_requires_low_mean_motion_and_circular_orbit(self):
        assert is_geostationary(make_satrec([0, 0, 0], [0, 0, 0], no_kozai=GEO_MEAN_MOTION_RAD_MIN))
        assert not is_geostationary(make_satrec([0, 0, 0], [0, 0, 0], no_kozai=GEO_MEAN_MOTION_RAD_MIN, ecco=0.8))
        assert not is_geostationary(make_satrec([0, 0, 0], [0, 0, 0]))

    @pytest.mark.parametrize("name, expected", [
        ("COSMOS 2251 DEB", True), ("CZ-4C R/B", True), ("Falcon 9 stage", True),
        ("STARLINK-1007", False), ("ISS (ZARYA)", False),
    ])
    def test_inactive_object_detection(self, name, expected):
        assert is_inactive_object(name) is expected


class TestClassifyEvent:
    @pytest.mark.parametrize("miss_km, rel_vel, both_geo, inactive, expected", [
        (1.0, 0.005, False, False, "DOCKING"),
        (1.0, 0.005, False, True, "DOCKING"),
        (10.0, 0.05, False, False, "FORMATION"),
        (10.0, 0.05, True, False, "GEO_NEIGHBOR"),
        (10.0, 0.05, False, True, "COLLISION"),
        (10.0, 0.05, True, True, "COLLISION"),
        (1.0, 0.5, False, False, "COLLISION"),
        (20.0, 0.05, False, False, "COLLISION"),
    ])
    def test_classification_matrix(self, miss_km, rel_vel, both_geo, inactive, expected):
        assert classify_event(miss_km, rel_vel, both_geo, inactive) == expected


class TestComputeConjunctionForPair:
    def test_far_pair_skips_refinement(self):
        sat1 = make_satrec([0, 0, 0], [0, 0, 0])
        sat2 = make_satrec([1000, 0, 0], [0, 1, 0])

        result = assess(sat1, sat2, propagate=failing_propagate)

        assert result.score == 0.0
        assert result.miss_distance_km == pytest.approx(1000.0)

    def test_head_on_approach_is_collision_with_full_score(self):
        sat1 = make_satrec([0, 0, 0], [0, 0, 0])
        sat2 = make_satrec([100, 0, 0], [-10, 0, 0])

        result = assess(sat1, sat2)

        assert result.event_type == "COLLISION"
        assert result.miss_distance_km == pytest.approx(0.0, abs=1e-6)
        assert result.score == pytest.approx(1.0)
        assert result.rel_velocity_km_s == pytest.approx(10.0)

    def test_slow_close_approach_is_docking(self):
        sat1 = make_satrec([0, 0, 0], [7.0, 0, 0])
        sat2 = make_satrec([0.5, 0, 0], [7.005, 0, 0])

        result = assess(sat1, sat2)

        assert result.event_type == "DOCKING"
        assert result.score == 1.0
        assert result.miss_distance_km < 5.0
        assert result.rel_velocity_km_s < 0.10

    def test_geo_pair_in_formation_range_is_geo_neighbor(self):
        geo = {"no_kozai": GEO_MEAN_MOTION_RAD_MIN, "ecco": 0.0001}
        sat1 = make_satrec([0, 0, 0], [3.07, 0, 0], **geo)
        sat2 = make_satrec([0, 8.0, 0], [3.07, 0, 0], **geo)

        result = assess(sat1, sat2)

        assert result.event_type == "GEO_NEIGHBOR"

    def test_debris_in_formation_range_is_collision(self):
        sat1 = make_satrec([0, 0, 0], [7.0, 0, 0])
        sat2 = make_satrec([0, 8.0, 0], [7.0, 0, 0])

        result = assess(sat1, sat2, sat1_name="STARLINK-1007", sat2_name="FENGYUN 1C DEB")

        assert result.event_type == "COLLISION"

    def test_refinement_failure_propagates(self):
        sat1 = make_satrec([0, 0, 0], [0, 0, 0])
        sat2 = make_satrec([100, 0, 0], [-10, 0, 0])

        with pytest.raises(RuntimeError):
            assess(sat1, sat2, propagate=failing_propagate)
