"""Capacity-planning scenarios for a growing constellation with limited ground stations.

Every satellite needs a fixed contact time per day. The scenarios measure the
share the stations cannot deliver and search for the extra stations that halve it.
"""
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import List, Optional, Tuple

from ground_scheduling_config import (
    CANDIDATE_GROUND_STATIONS,
    DEFAULT_CONTACT_MINUTES_PER_DAY,
    DEFAULT_SCENARIO_DURATION_HOURS,
    MAX_ADDITIONAL_STATIONS_SEARCH,
    NEGLIGIBLE_UNMET_RATIO,
    SCENARIO_SATELLITE_COUNTS,
    SCENARIO_STATION_COUNTS,
    TARGET_UNMET_REDUCTION_PCT,
)
from planner.ground_scheduler import contact_capacity
from processing.ground_station import GroundStation, compute_all_pass_windows
from processing.propagator import tle_to_satrec
from processing.timeutil import utc_now
from service.errors import EmptyCatalogueError
from service.tle_service import TleService


@dataclass
class ScenarioResult:
    """Contact time for one satellite/station combination.

    ``additional_stations_for_target`` is ``None`` when the candidate pool is
    exhausted before the target is reached.
    """
    num_satellites: int
    actual_satellites_used: int
    num_stations: int
    total_passes: int
    demand_minutes: float
    delivered_minutes: float
    out_of_view_minutes: float
    stations_busy_minutes: float
    unmet_pct: float
    additional_stations_for_target: Optional[int]
    additional_stations_path: Optional[List[str]]  # In the order chosen by the greedy search.


class CapacityPlanningService:
    """Runs contact capacity scenarios over the reference orbit population."""

    def __init__(self, tle: TleService):
        self._tle = tle

    def _load_satellites(self, count: int) -> List[Tuple[int, str, object]]:
        """Load up to ``count`` real objects closest to the reference SSO profile."""
        return [
            (row["norad_id"], row["sat_name"], tle_to_satrec(row["line1"], row["line2"]))
            for row in self._tle.get_satellites_by_orbit_profile(limit=count)
        ]

    def _build_stations(self, count: int) -> List[GroundStation]:
        """Return the first ``count`` candidate stations."""
        pool = CANDIDATE_GROUND_STATIONS[:count]
        return [GroundStation(name=s["name"], lat_deg=s["lat_deg"], lon_deg=s["lon_deg"]) for s in pool]

    def _stations_needed_for_target(
            self,
            satellites: List[Tuple[int, str, object]],
            base_station_count: int,
            base_windows: list,
            demand_s: int,
            start_utc: datetime,
            end_utc: datetime,
            reduction_pct: float = TARGET_UNMET_REDUCTION_PCT,
    ) -> Tuple[Optional[int], List[str]]:
        """Greedily add the candidate station that delivers the most additional contact time.

        Pass windows per candidate are computed once and reused across steps.

        Returns:
            ``(0, [])`` when the demand is practically met, ``(n, path)`` when the target is
            reached after ``n`` stations, otherwise ``(None, path)``.
        """
        def unmet_ratio(windows: list) -> float:
            return contact_capacity(windows, len(satellites), demand_s).unmet_ratio

        base_ratio = unmet_ratio(base_windows)
        if base_ratio <= NEGLIGIBLE_UNMET_RATIO:
            return 0, []

        target_ratio = base_ratio * (1.0 - reduction_pct / 100.0)
        remaining_pool = CANDIDATE_GROUND_STATIONS[base_station_count:]
        max_extra = min(MAX_ADDITIONAL_STATIONS_SEARCH, len(remaining_pool))
        if max_extra == 0:
            return None, []

        candidate_windows = {}
        for cand in remaining_pool:
            station = GroundStation(name=cand["name"], lat_deg=cand["lat_deg"], lon_deg=cand["lon_deg"])
            candidate_windows[cand["name"]] = compute_all_pass_windows(
                satellites, [station], start_utc, end_utc
            )

        accumulated_windows = list(base_windows)
        available = dict(candidate_windows)
        chosen_names: List[str] = []

        for extra in range(1, max_extra + 1):
            ratios = {name: unmet_ratio(accumulated_windows + windows) for name, windows in available.items()}
            best_name = min(ratios, key=ratios.get)
            accumulated_windows.extend(available.pop(best_name))
            chosen_names.append(best_name)

            if ratios[best_name] <= target_ratio:
                return extra, chosen_names

        return None, chosen_names

    def run_scenario(
            self,
            num_satellites: int,
            num_stations: int,
            duration_hours: int = DEFAULT_SCENARIO_DURATION_HOURS,
            contact_minutes_per_day: int = DEFAULT_CONTACT_MINUTES_PER_DAY,
    ) -> ScenarioResult:
        """Compute the unmet demand and the extra stations needed for one combination.

        Raises:
            EmptyCatalogueError: If no satellite matches the reference orbit.
        """
        start_utc = utc_now()
        end_utc = start_utc + timedelta(hours=duration_hours)

        satellites = self._load_satellites(num_satellites)
        if not satellites:
            raise EmptyCatalogueError("Referans yörüngeye uygun uydu yok. Önce TLE verilerini güncelleyin.")
        stations = self._build_stations(num_stations)

        windows = compute_all_pass_windows(satellites, stations, start_utc, end_utc)
        demand_s = round(contact_minutes_per_day * 60 * duration_hours / 24)
        capacity = contact_capacity(windows, len(satellites), demand_s)

        additional_needed, stations_path = self._stations_needed_for_target(
            satellites, num_stations, windows, demand_s, start_utc, end_utc
        )

        return ScenarioResult(
            num_satellites=num_satellites,
            actual_satellites_used=len(satellites),
            num_stations=num_stations,
            total_passes=len(windows),
            demand_minutes=capacity.demand_s / 60,
            delivered_minutes=capacity.delivered_s / 60,
            out_of_view_minutes=capacity.out_of_view_s / 60,
            stations_busy_minutes=capacity.stations_busy_s / 60,
            unmet_pct=capacity.unmet_ratio * 100,
            additional_stations_for_target=additional_needed,
            additional_stations_path=stations_path or None,
        )

    def run_all_scenarios(
            self,
            satellite_counts: List[int] = None,
            station_counts: List[int] = None,
            duration_hours: int = DEFAULT_SCENARIO_DURATION_HOURS,
            contact_minutes_per_day: int = DEFAULT_CONTACT_MINUTES_PER_DAY,
    ) -> List[ScenarioResult]:
        """Run a scenario for every satellite-count x station-count combination."""
        satellite_counts = satellite_counts or SCENARIO_SATELLITE_COUNTS
        station_counts = station_counts or SCENARIO_STATION_COUNTS

        return [
            self.run_scenario(n_sat, n_stat, duration_hours, contact_minutes_per_day)
            for n_sat in satellite_counts
            for n_stat in station_counts
        ]
