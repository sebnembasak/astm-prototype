import logging
import math
import time
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Dict, Iterable, List, Optional, Tuple

from backend.models.db import connection
from backend.repositories import ground_stations
from backend.repositories import satellites as satellite_repository
from ground_scheduling_config import CANDIDATE_GROUND_STATIONS, DEFAULT_MIN_ELEVATION_DEG, DEFAULT_STATION_ALT_KM
from processing.ground_station import GroundStation, PassWindow, compute_all_pass_windows
from processing.orbital_elements import MeanElements
from processing.orbital_lifetime import estimate_lifetime_days, project_bstar
from processing.propagator import tle_age_days
from processing.timeutil import utc_now
from service.errors import EmptyCatalogueError, UnknownStationError
from service.tle_service import CatalogueSatellite, TleService

logger = logging.getLogger(__name__)

ANALYSIS_DAYS = 7
CANDIDATE_STEP_MINUTES = 30
DEFAULT_SATELLITE_LIMIT = 30
TOP_N = 3

_WEIGHT_HIGH = 3.0  # Lifetime under 180 days.
_WEIGHT_MED = 2.0  # Lifetime 180-365 days.
_WEIGHT_LOW = 1.0  # Lifetime over 365 days or unknown.


def _weight_from_lifetime(lifetime_days: float) -> float:
    if lifetime_days < 180:
        return _WEIGHT_HIGH
    if lifetime_days < 365:
        return _WEIGHT_MED
    return _WEIGHT_LOW


ScoredWindow = Tuple[float, datetime, List["PassLostDetail"]]  # Cost, start and lost passes.


def _first_disjoint(ranked: Iterable[ScoredWindow], duration: timedelta, count: int) -> List[ScoredWindow]:
    """Take up to ``count`` windows in ranking order, skipping any that overlaps an earlier choice."""
    chosen: List[ScoredWindow] = []
    for window in ranked:
        if all(abs(window[1] - other[1]) >= duration for other in chosen):
            chosen.append(window)
            if len(chosen) == count:
                break
    return chosen


@dataclass
class SatelliteWeightDetail:
    norad_id: int
    sat_name: str
    altitude_km: float
    bstar: float
    estimated_lifetime_days: Optional[float]  # None when drag is not measurable.
    weight: float
    bstar_history_points: int = 0
    bstar_source: str = "snapshot"  # "regression" or "snapshot".


@dataclass
class PassLostDetail:
    sat_norad_id: int
    sat_name: str
    aos: datetime
    los: datetime
    duration_s: float
    max_elevation_deg: float
    satellite_weight: float


@dataclass
class WindowRecommendation:
    rank: int
    start_utc: datetime
    end_utc: datetime
    cost_score: float
    passes_lost: int
    contact_minutes_lost: float
    passes_lost_detail: List[PassLostDetail]


@dataclass
class WindowCost:
    start_utc: datetime
    cost_score: float


@dataclass
class MaintenanceAnalysisResult:
    station_name: str
    station_lat: float
    station_lon: float
    duration_hours: float
    analysis_start_utc: datetime
    analysis_end_utc: datetime
    total_satellites_analyzed: int
    oldest_tle_days: float  # Pass times drift as the TLEs age.
    total_passes_in_period: int
    total_contact_minutes: float
    window_costs: List[WindowCost]  # Every candidate window in time order.
    satellite_weight_details: List[SatelliteWeightDetail]
    best_windows: List[WindowRecommendation]
    worst_windows: List[WindowRecommendation]
    computation_time_s: float


class MaintenanceService:
    """Ranks ground-station maintenance windows by the weighted contact time they would cost."""

    def __init__(self, tle: TleService):
        self._tle = tle

    def _resolve_station(self, name: str) -> Optional[GroundStation]:
        """Look the station up in the database, then in the candidate configuration."""
        with connection() as conn:
            row = ground_stations.find_by_name(conn, name)
        if row:
            return GroundStation(
                name=row["name"], lat_deg=row["lat"], lon_deg=row["lon"],
                alt_km=row["alt_km"], min_elevation_deg=row["min_elevation_deg"],
            )
        for cfg in CANDIDATE_GROUND_STATIONS:
            if cfg["name"].lower() == name.lower():
                return GroundStation(
                    name=cfg["name"], lat_deg=cfg["lat_deg"], lon_deg=cfg["lon_deg"],
                    alt_km=DEFAULT_STATION_ALT_KM, min_elevation_deg=DEFAULT_MIN_ELEVATION_DEG,
                )
        return None

    def _build_weights(
        self, satellites: List[CatalogueSatellite], now_utc: datetime
    ) -> Tuple[Dict[int, float], List[SatelliteWeightDetail]]:
        """Weight each satellite by estimated lifetime; short-lived ones lose more per missed pass."""
        weights: Dict[int, float] = {}
        details: List[SatelliteWeightDetail] = []

        with connection() as conn:
            histories = satellite_repository.list_histories(conn, [satellite.norad_id for satellite in satellites])

        for norad_id, name, satrec in satellites:
            snapshot_bstar = float(satrec.bstar)
            alt_km = MeanElements.from_satrec(satrec).mean_altitude_km
            try:
                reg_bstar, hist_pts, bstar_source = project_bstar(histories[norad_id], now_utc)
            except ValueError as exc:
                logger.warning("B* regression failed for NORAD %s, using the latest value: %s", norad_id, exc)
                reg_bstar, hist_pts, bstar_source = None, 0, "snapshot"

            effective_bstar = reg_bstar if reg_bstar is not None else snapshot_bstar
            lifetime = estimate_lifetime_days(effective_bstar, alt_km)
            weight = _weight_from_lifetime(lifetime)
            lifetime_out = None if math.isinf(lifetime) else round(lifetime, 0)

            weights[norad_id] = weight
            details.append(SatelliteWeightDetail(
                norad_id=norad_id,
                sat_name=name,
                altitude_km=round(alt_km, 1),
                bstar=effective_bstar,
                estimated_lifetime_days=lifetime_out,
                weight=weight,
                bstar_history_points=hist_pts,
                bstar_source=bstar_source,
            ))

        return weights, details

    def _score_window(
        self,
        win_start: datetime,
        win_end: datetime,
        all_passes: List[PassWindow],
        weights: Dict[int, float],
    ) -> Tuple[float, List[PassLostDetail]]:
        """Sum of ``duration_s * weight`` over passes overlapping the window."""
        lost: List[PassLostDetail] = []
        cost = 0.0
        for pw in all_passes:
            if pw.aos < win_end and pw.los > win_start:
                w = weights.get(pw.sat_id, _WEIGHT_LOW)
                cost += pw.duration_s * w
                lost.append(PassLostDetail(
                    sat_norad_id=pw.sat_id, sat_name=pw.sat_name,
                    aos=pw.aos, los=pw.los, duration_s=pw.duration_s,
                    max_elevation_deg=pw.max_elevation_deg, satellite_weight=w,
                ))
        return cost, lost

    def analyze(
        self,
        station_name: str,
        duration_hours: float,
        priority_norad_ids: Optional[List[int]] = None,
        satellite_limit: int = DEFAULT_SATELLITE_LIMIT,
    ) -> MaintenanceAnalysisResult:
        t0 = time.monotonic()

        station = self._resolve_station(station_name)
        if station is None:
            raise UnknownStationError(station_name)

        satellites = self._tle.get_satellites_by_orbit_profile(
            limit=satellite_limit, always_include=priority_norad_ids or [],
        )
        if not satellites:
            raise EmptyCatalogueError("The catalogue has no satellites")

        now_utc = utc_now()
        analysis_end = now_utc + timedelta(days=ANALYSIS_DAYS)

        weights, weight_details = self._build_weights(satellites, now_utc)

        all_passes = compute_all_pass_windows(
            satellites=satellites,
            stations=[station],
            start_utc=now_utc,
            end_utc=analysis_end,
        )

        total_contact_minutes = sum(pw.duration_s for pw in all_passes) / 60.0

        step = timedelta(minutes=CANDIDATE_STEP_MINUTES)
        duration = timedelta(hours=duration_hours)
        candidates: List[datetime] = []
        t = now_utc
        while t + duration <= analysis_end:
            candidates.append(t)
            t += step

        scored: List[ScoredWindow] = []
        for win_start in candidates:
            cost, lost = self._score_window(win_start, win_start + duration, all_passes, weights)
            scored.append((cost, win_start, lost))

        window_costs = [WindowCost(start, round(cost, 1)) for cost, start, _ in scored]
        scored.sort(key=lambda x: x[0])

        def _rec(rank, cost, start, lost) -> WindowRecommendation:
            return WindowRecommendation(
                rank=rank, start_utc=start, end_utc=start + duration,
                cost_score=round(cost, 1), passes_lost=len(lost),
                contact_minutes_lost=round(sum(p.duration_s for p in lost) / 60.0, 1),
                passes_lost_detail=sorted(lost, key=lambda p: p.aos),
            )

        best = [_rec(i, *item) for i, item in enumerate(_first_disjoint(scored, duration, TOP_N), start=1)]
        worst = [_rec(i, *item) for i, item in enumerate(_first_disjoint(reversed(scored), duration, TOP_N), start=1)]

        return MaintenanceAnalysisResult(
            station_name=station.name,
            station_lat=station.lat_deg,
            station_lon=station.lon_deg,
            duration_hours=duration_hours,
            analysis_start_utc=now_utc,
            analysis_end_utc=analysis_end,
            total_satellites_analyzed=len(satellites),
            oldest_tle_days=round(max(tle_age_days(satellite.satrec, now_utc) for satellite in satellites), 1),
            total_passes_in_period=len(all_passes),
            total_contact_minutes=round(total_contact_minutes, 1),
            window_costs=window_costs,
            satellite_weight_details=weight_details,
            best_windows=best,
            worst_windows=worst,
            computation_time_s=round(time.monotonic() - t0, 1),
        )
