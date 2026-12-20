"""Capacity-planning scenarios for a growing constellation with limited ground stations.

Measures the share of passes lost to station conflicts for satellite/station
count combinations and searches for the extra stations needed to halve that loss.
"""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import List, Optional, Tuple

from backend.models.db import get_conn
from ground_scheduling_config import (
    CANDIDATE_GROUND_STATIONS,
    DEFAULT_SCENARIO_DURATION_HOURS,
    MAX_ADDITIONAL_STATIONS_SEARCH,
    SCENARIO_SATELLITE_COUNTS,
    SCENARIO_STATION_COUNTS,
    TARGET_CAPACITY_LOSS_REDUCTION_PCT,
)
from planner.ground_scheduler import schedule_passes
from processing.ground_station import GroundStation, compute_all_pass_windows
from processing.propagate_wrapper import propagate_satrec_single
from service.tle_service import tle_service


@dataclass
class ScenarioResult:
    """Capacity loss for one satellite/station combination.

    ``additional_stations_for_target`` is ``None`` when the candidate pool is
    exhausted before the loss reduction target is reached.
    """
    num_satellites: int
    actual_satellites_used: int
    num_stations: int
    total_passes: int
    missed_passes: int
    capacity_loss_pct: float
    additional_stations_for_target: Optional[int]
    additional_stations_path: Optional[List[str]]  # In the order chosen by the greedy search.


class CapacityPlanningService:
    """Runs capacity-loss scenarios over the reference orbit population."""

    def _load_satellites(self, count: int) -> List[Tuple[int, str, object]]:
        """Load up to ``count`` real objects closest to the reference SSO profile."""
        rows = tle_service.get_satellites_by_orbit_profile(limit=count)
        satellites = []
        for row in rows:
            satrec = tle_service.get_satrec_by_id(row["id"])
            if satrec is not None:
                satellites.append((row["id"], row["sat_name"], satrec))
        return satellites

    def _build_stations(self, count: int) -> List[GroundStation]:
        """Return the first ``count`` candidate stations."""
        pool = CANDIDATE_GROUND_STATIONS[:count]
        return [GroundStation(name=s["name"], lat_deg=s["lat_deg"], lon_deg=s["lon_deg"]) for s in pool]

    def _stations_needed_for_target(
            self,
            satellites: List[Tuple[int, str, object]],
            base_station_count: int,
            base_windows: list,
            base_loss_ratio: float,
            start_utc: datetime,
            end_utc: datetime,
            reduction_pct: float = TARGET_CAPACITY_LOSS_REDUCTION_PCT,
    ) -> Tuple[Optional[int], List[str]]:
        """Greedily add the candidate station that reduces capacity loss the most.

        Each step evaluates every unused candidate, because polar stations can
        increase loss for SSO populations and a fixed order would pick them.
        Pass windows per candidate are computed once and reused across steps.

        Returns:
            ``(0, [])`` when there is no loss, ``(n, path)`` when the target is
            reached after ``n`` stations, otherwise ``(None, path)``.
        """
        if base_loss_ratio <= 0.0:
            return 0, []

        target_ratio = base_loss_ratio * (1.0 - reduction_pct / 100.0)
        remaining_pool = CANDIDATE_GROUND_STATIONS[base_station_count:]
        max_extra = min(MAX_ADDITIONAL_STATIONS_SEARCH, len(remaining_pool))
        if max_extra == 0:
            return None, []

        candidate_windows = {}
        for cand in remaining_pool:
            station = GroundStation(name=cand["name"], lat_deg=cand["lat_deg"], lon_deg=cand["lon_deg"])
            candidate_windows[cand["name"]] = compute_all_pass_windows(
                satellites, [station], start_utc, end_utc, propagate_satrec_single
            )

        accumulated_windows = list(base_windows)
        available = dict(candidate_windows)
        chosen_names: List[str] = []

        for extra in range(1, max_extra + 1):
            best_name, best_windows, best_loss = None, None, None
            for name, windows in available.items():
                trial_loss = schedule_passes(accumulated_windows + windows).capacity_loss_ratio
                if best_loss is None or trial_loss < best_loss:
                    best_name, best_windows, best_loss = name, windows, trial_loss

            accumulated_windows.extend(best_windows)
            available.pop(best_name)
            chosen_names.append(best_name)

            if best_loss <= target_ratio:
                return extra, chosen_names

        return None, chosen_names

    def run_scenario(
            self,
            num_satellites: int,
            num_stations: int,
            duration_hours: int = DEFAULT_SCENARIO_DURATION_HOURS,
    ) -> ScenarioResult:
        """Compute capacity loss and the extra stations needed for one combination."""
        start_utc = datetime.now(timezone.utc)
        end_utc = start_utc + timedelta(hours=duration_hours)

        satellites = self._load_satellites(num_satellites)
        stations = self._build_stations(num_stations)

        windows = compute_all_pass_windows(satellites, stations, start_utc, end_utc, propagate_satrec_single)
        base_result = schedule_passes(windows)

        additional_needed, stations_path = self._stations_needed_for_target(
            satellites, num_stations, windows, base_result.capacity_loss_ratio, start_utc, end_utc
        )

        return ScenarioResult(
            num_satellites=num_satellites,
            actual_satellites_used=len(satellites),
            num_stations=num_stations,
            total_passes=base_result.total_passes,
            missed_passes=base_result.missed_passes,
            capacity_loss_pct=base_result.capacity_loss_ratio * 100.0,
            additional_stations_for_target=additional_needed,
            additional_stations_path=stations_path or None,
        )

    def run_all_scenarios(
            self,
            satellite_counts: List[int] = None,
            station_counts: List[int] = None,
            duration_hours: int = DEFAULT_SCENARIO_DURATION_HOURS,
    ) -> List[ScenarioResult]:
        """Run a scenario for every satellite-count x station-count combination."""
        satellite_counts = satellite_counts or SCENARIO_SATELLITE_COUNTS
        station_counts = station_counts or SCENARIO_STATION_COUNTS

        return [
            self.run_scenario(num_satellites=n_sat, num_stations=n_stat, duration_hours=duration_hours)
            for n_sat in satellite_counts
            for n_stat in station_counts
        ]

    def save_scenario_results(self, scenario_label: str, num_stations: int, num_satellites: int) -> None:
        """Persist the schedule assignments of one scenario to ``scheduling_results``."""
        start_utc = datetime.now(timezone.utc)
        end_utc = start_utc + timedelta(hours=DEFAULT_SCENARIO_DURATION_HOURS)

        satellites = self._load_satellites(num_satellites)
        stations = self._build_stations(num_stations)
        windows = compute_all_pass_windows(satellites, stations, start_utc, end_utc, propagate_satrec_single)
        result = schedule_passes(windows)

        now = datetime.now(timezone.utc).isoformat()
        conn = get_conn()
        cur = conn.cursor()
        for a in result.assignments:
            cur.execute("""
                INSERT INTO scheduling_results
                    (scenario_label, sat_id, station_name, aos, los, assigned, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (
                scenario_label, a.sat_id, a.station_name, a.aos.isoformat(), a.los.isoformat(),
                int(a.assigned), now,
            ))
        conn.commit()
        conn.close()


capacity_planning_service = CapacityPlanningService()
