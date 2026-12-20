from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
from typing import Dict, List

from processing.ground_station import PassWindow


@dataclass
class ScheduleAssignment:
    sat_id: int
    sat_name: str
    station_name: str
    aos: datetime
    los: datetime
    assigned: bool


@dataclass
class ScheduleResult:
    assignments: List[ScheduleAssignment]
    total_passes: int
    missed_passes: int
    missed_duration_s: float
    capacity_loss_ratio: float
    station_utilization: Dict[str, int]


def schedule_passes(windows: List[PassWindow]) -> ScheduleResult:
    """Assign passes per station with earliest-finish-time greedy scheduling.

    Each station is an independent single resource, and EFT maximises the
    number of non-overlapping passes it can serve. Passes that cannot be
    assigned count as missed.
    """
    by_station: Dict[str, List[PassWindow]] = defaultdict(list)
    for w in windows:
        by_station[w.station_name].append(w)

    assignments: List[ScheduleAssignment] = []
    missed_passes = 0
    missed_duration_s = 0.0
    station_utilization: Dict[str, int] = {}

    for station_name, station_windows in by_station.items():
        ordered = sorted(station_windows, key=lambda w: w.los)
        busy_until: datetime = None
        assigned_count = 0

        for w in ordered:
            if busy_until is None or busy_until <= w.aos:
                busy_until = w.los
                assigned_count += 1
                assignments.append(ScheduleAssignment(
                    sat_id=w.sat_id, sat_name=w.sat_name, station_name=station_name,
                    aos=w.aos, los=w.los, assigned=True,
                ))
            else:
                missed_passes += 1
                missed_duration_s += w.duration_s
                assignments.append(ScheduleAssignment(
                    sat_id=w.sat_id, sat_name=w.sat_name, station_name=station_name,
                    aos=w.aos, los=w.los, assigned=False,
                ))

        station_utilization[station_name] = assigned_count

    total_passes = len(windows)
    capacity_loss_ratio = (missed_passes / total_passes) if total_passes else 0.0

    return ScheduleResult(
        assignments=assignments,
        total_passes=total_passes,
        missed_passes=missed_passes,
        missed_duration_s=missed_duration_s,
        capacity_loss_ratio=capacity_loss_ratio,
        station_utilization=station_utilization,
    )
