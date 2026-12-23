from dataclasses import dataclass
from datetime import datetime, timezone

import numpy as np
import pytest

from processing.conjunction import (
    assess_pair,
    classify_event,
    distance_score,
    is_geostationary,
    is_inactive_object,
    refine_tca,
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


def assess(sat1: FakeSatrec, sat2: FakeSatrec, estimate_s: float = 0.0):
    return assess_pair(sat1, sat2, EPOCH, estimate_s, 7200.0, linear_propagate)


class TestRefineTca:
    def test_finds_the_exact_approach_from_a_rough_estimate(self):
        sat1 = make_satrec([0, 0, 0], [0, 0, 0])
        sat2 = make_satrec([100, 0, 0], [-10, 0, 0])

        tca, miss, rel_vel = refine_tca(sat1, sat2, EPOCH, 25.0, 7200.0, linear_propagate)

        assert (tca - EPOCH).total_seconds() == pytest.approx(10.0, abs=0.02)
        assert miss == pytest.approx(0.0, abs=0.1)
        assert rel_vel == pytest.approx(10.0)


class TestDistanceScore:
    @pytest.mark.parametrize("miss_km, expected", [
        (1.0, 1.0), (3.0, 0.5), (5.0, 0.0),
    ])
    def test_linear_between_critical_and_monitoring_thresholds(self, miss_km, expected):
        assert distance_score(miss_km) == pytest.approx(expected)


class TestObjectPredicates:
    def test_geostationary_requires_low_mean_motion_and_circular_orbit(self):
        assert is_geostationary(make_satrec([0, 0, 0], [0, 0, 0], no_kozai=GEO_MEAN_MOTION_RAD_MIN))
        assert not is_geostationary(make_satrec([0, 0, 0], [0, 0, 0], no_kozai=GEO_MEAN_MOTION_RAD_MIN, ecco=0.8))
        assert not is_geostationary(make_satrec([0, 0, 0], [0, 0, 0]))

    @pytest.mark.parametrize("name, expected", [
        ("COSMOS 2251 DEB", True), ("CZ-4C R/B", True), ("STARLINK-1007", False),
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


class TestAssessPair:
    def test_head_on_approach_is_collision_with_full_score(self):
        sat1 = make_satrec([0, 0, 0], [0, 0, 0])
        sat2 = make_satrec([100, 0, 0], [-10, 0, 0])

        result = assess(sat1, sat2, estimate_s=10.0)

        assert result.event_type == "COLLISION"
        assert result.miss_distance_km == pytest.approx(0.0, abs=0.1)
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
