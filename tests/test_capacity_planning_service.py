from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from processing.ground_station import PassWindow
from service.capacity_planning_service import CapacityPlanningService

EPOCH = datetime(2026, 1, 1, tzinfo=timezone.utc)


def make_window(sat_id, station_name, aos_offset_s, los_offset_s):
    return PassWindow(
        sat_id=sat_id, sat_name=f"SAT-{sat_id}", station_name=station_name,
        aos=EPOCH + timedelta(seconds=aos_offset_s),
        los=EPOCH + timedelta(seconds=los_offset_s),
        max_elevation_deg=45.0,
    )


# Ordered worst-first so that picking by list order would choose the wrong station.
FAKE_STATION_POOL = [
    {"name": "Worse", "lat_deg": 0.0, "lon_deg": 0.0},
    {"name": "Small", "lat_deg": 10.0, "lon_deg": 10.0},
    {"name": "Big", "lat_deg": 20.0, "lon_deg": 20.0},
]

# Conflict-free windows each candidate contributes; more windows dilute the loss ratio further.
CANDIDATE_WINDOW_COUNTS = {"Worse": 0, "Small": 1, "Big": 5}


def fake_compute_all_pass_windows(satellites, stations, start_utc, end_utc, propagate_func):
    station = stations[0]
    count = CANDIDATE_WINDOW_COUNTS[station.name]
    return [
        make_window(sat_id=100 + i, station_name=station.name, aos_offset_s=i * 1000, los_offset_s=i * 1000 + 100)
        for i in range(count)
    ]


# Strongest candidate first: it represents an already deployed station and must be skipped.
FAKE_STATION_POOL_BEST_FIRST = [
    {"name": "BestButAlreadyUsed", "lat_deg": 0.0, "lon_deg": 0.0},
    {"name": "SecondBest", "lat_deg": 10.0, "lon_deg": 10.0},
    {"name": "Worst", "lat_deg": 20.0, "lon_deg": 20.0},
]
WINDOW_COUNTS_BEST_FIRST = {"BestButAlreadyUsed": 10, "SecondBest": 3, "Worst": 0}


def fake_compute_all_pass_windows_best_first(satellites, stations, start_utc, end_utc, propagate_func):
    station = stations[0]
    count = WINDOW_COUNTS_BEST_FIRST[station.name]
    return [
        make_window(sat_id=200 + i, station_name=station.name, aos_offset_s=i * 1000, los_offset_s=i * 1000 + 100)
        for i in range(count)
    ]


class TestStationsNeededForTargetGreedy:

    def setup_method(self):
        self.svc = CapacityPlanningService()
        # Two overlapping passes on one station: one is lost, loss ratio 0.5.
        self.base_windows = [
            make_window(sat_id=1, station_name="Base", aos_offset_s=0, los_offset_s=100),
            make_window(sat_id=2, station_name="Base", aos_offset_s=50, los_offset_s=150),
        ]

    @patch("service.capacity_planning_service.CANDIDATE_GROUND_STATIONS", FAKE_STATION_POOL)
    @patch("service.capacity_planning_service.compute_all_pass_windows", side_effect=fake_compute_all_pass_windows)
    def test_greedy_picks_best_station_not_list_order(self, mock_compute):
        extra, path = self.svc._stations_needed_for_target(
            satellites=[], base_station_count=0, base_windows=self.base_windows,
            base_loss_ratio=0.5, start_utc=EPOCH, end_utc=EPOCH + timedelta(hours=24),
            reduction_pct=50.0,
        )
        assert path[0] == "Big"
        assert extra == 1

    @patch("service.capacity_planning_service.CANDIDATE_GROUND_STATIONS", FAKE_STATION_POOL)
    @patch("service.capacity_planning_service.compute_all_pass_windows", side_effect=fake_compute_all_pass_windows)
    def test_unreachable_target_returns_none_with_attempted_path(self, mock_compute):
        extra, path = self.svc._stations_needed_for_target(
            satellites=[], base_station_count=0, base_windows=self.base_windows,
            base_loss_ratio=0.5, start_utc=EPOCH, end_utc=EPOCH + timedelta(hours=24),
            reduction_pct=99.0,
        )
        assert extra is None
        assert path == ["Big", "Small", "Worse"]

    def test_zero_base_loss_returns_zero_without_computing(self):
        extra, path = self.svc._stations_needed_for_target(
            satellites=[], base_station_count=0, base_windows=[],
            base_loss_ratio=0.0, start_utc=EPOCH, end_utc=EPOCH + timedelta(hours=24),
        )
        assert (extra, path) == (0, [])

    @patch("service.capacity_planning_service.CANDIDATE_GROUND_STATIONS", FAKE_STATION_POOL_BEST_FIRST)
    @patch("service.capacity_planning_service.compute_all_pass_windows",
           side_effect=fake_compute_all_pass_windows_best_first)
    def test_base_station_count_excludes_already_used_candidates(self, mock_compute):
        extra, path = self.svc._stations_needed_for_target(
            satellites=[], base_station_count=1, base_windows=self.base_windows,
            base_loss_ratio=0.5, start_utc=EPOCH, end_utc=EPOCH + timedelta(hours=24),
            reduction_pct=50.0,
        )
        assert "BestButAlreadyUsed" not in path
        assert path == ["SecondBest"]
        assert extra == 1

    @patch("service.capacity_planning_service.CANDIDATE_GROUND_STATIONS", FAKE_STATION_POOL_BEST_FIRST)
    @patch("service.capacity_planning_service.compute_all_pass_windows",
           side_effect=fake_compute_all_pass_windows_best_first)
    def test_base_station_count_two_excludes_two_already_used_candidates(self, mock_compute):
        extra, path = self.svc._stations_needed_for_target(
            satellites=[], base_station_count=2, base_windows=self.base_windows,
            base_loss_ratio=0.5, start_utc=EPOCH, end_utc=EPOCH + timedelta(hours=24),
            reduction_pct=99.0,
        )
        assert extra is None
        assert path == ["Worst"]
        assert "BestButAlreadyUsed" not in path
        assert "SecondBest" not in path
