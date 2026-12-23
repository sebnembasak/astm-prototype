from dataclasses import dataclass
from typing import Dict, List

from processing.ground_station import PassWindow


@dataclass
class ConflictPair:
    """Two passes that overlap in time at the same station."""
    station_name: str
    window_a: PassWindow
    window_b: PassWindow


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
