from dataclasses import dataclass
from typing import Dict, List, Tuple

from processing.ground_station import PassWindow


@dataclass
class ConflictPair:
    """Two passes that overlap in time at the same station."""
    station_name: str
    window_a: PassWindow
    window_b: PassWindow

    @property
    def overlap_s(self) -> float:
        overlap_start = max(self.window_a.aos, self.window_b.aos)
        overlap_end = min(self.window_a.los, self.window_b.los)
        return max(0.0, (overlap_end - overlap_start).total_seconds())


def _windows_overlap(a: PassWindow, b: PassWindow) -> bool:
    return a.aos < b.los and b.aos < a.los


def detect_conflicts(windows: List[PassWindow]) -> List[ConflictPair]:
    """Overlapping pass pairs per station, found with an AOS-ordered sweep.

    A station can serve one satellite at a time, so every overlap is demand
    beyond its capacity.
    """
    by_station: Dict[str, List[PassWindow]] = {}
    for w in windows:
        by_station.setdefault(w.station_name, []).append(w)

    conflicts: List[ConflictPair] = []
    for station_name, station_windows in by_station.items():
        ordered = sorted(station_windows, key=lambda w: w.aos)
        for i in range(len(ordered)):
            for j in range(i + 1, len(ordered)):
                if ordered[j].aos >= ordered[i].los:
                    break
                if _windows_overlap(ordered[i], ordered[j]):
                    conflicts.append(ConflictPair(station_name, ordered[i], ordered[j]))

    return conflicts


def conflict_ratio(windows: List[PassWindow]) -> float:
    """Fraction of passes that overlap at least one other pass at the same station."""
    if not windows:
        return 0.0

    conflicting_ids: set[Tuple[int, str]] = set()
    for pair in detect_conflicts(windows):
        conflicting_ids.add((pair.window_a.sat_id, pair.window_a.aos.isoformat()))
        conflicting_ids.add((pair.window_b.sat_id, pair.window_b.aos.isoformat()))

    return len(conflicting_ids) / len(windows)
