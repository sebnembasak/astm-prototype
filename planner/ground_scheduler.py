"""Contact time that a set of ground stations can deliver to a constellation."""

from collections import defaultdict
from dataclasses import dataclass
from typing import Dict, List, Sequence, Tuple

import numpy as np
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import maximum_flow

from processing.ground_station import PassWindow


@dataclass(frozen=True)
class ContactCapacity:
    """Contact time in seconds, summed over all satellites."""
    demand_s: int
    visible_s: int  # Part of the demand during which any station sees the satellite.
    delivered_s: int

    @property
    def unmet_ratio(self) -> float:
        return 1.0 - self.delivered_s / self.demand_s

    @property
    def out_of_view_s(self) -> int:
        """Demand lost because no station sees the satellite long enough."""
        return self.demand_s - self.visible_s

    @property
    def stations_busy_s(self) -> int:
        """Demand lost because the stations in view serve other satellites."""
        return self.visible_s - self.delivered_s


def contact_capacity(windows: Sequence[PassWindow], num_satellites: int, demand_s: int) -> ContactCapacity:
    """Most contact time the stations can deliver when every satellite needs ``demand_s``.

    A station serves one satellite at a time and a satellite uses one station
    at a time. The passes are cut at every AOS and LOS, and the best schedule
    is a maximum flow: satellite -> satellite in interval -> station in
    interval. A pass may be shared between satellites and switching takes no
    time, so the result is an upper bound for a real schedule.
    """
    total_demand = num_satellites * demand_s
    if not windows:
        return ContactCapacity(total_demand, 0, 0)

    origin = min(window.aos for window in windows)
    spans = [
        (round((window.aos - origin).total_seconds()), round((window.los - origin).total_seconds()))
        for window in windows
    ]
    bounds = np.unique(spans)
    lengths = np.diff(bounds).tolist()

    source, sink = 0, 1
    nodes: Dict[Tuple, int] = {}
    edges: List[Tuple[int, int, int]] = []
    seen_s: Dict[int, int] = defaultdict(int)

    def node(key: Tuple) -> Tuple[int, bool]:
        is_new = key not in nodes
        return nodes.setdefault(key, len(nodes) + 2), is_new

    for window, (aos, los) in zip(windows, spans):
        satellite, is_new = node(("satellite", window.sat_id))
        if is_new:
            edges.append((source, satellite, demand_s))
        for interval in range(*np.searchsorted(bounds, (aos, los))):
            length = lengths[interval]
            satellite_slot, is_new = node(("satellite", window.sat_id, interval))
            if is_new:
                edges.append((satellite, satellite_slot, length))
                seen_s[window.sat_id] += length
            station_slot, is_new = node(("station", window.station_name, interval))
            if is_new:
                edges.append((station_slot, sink, length))
            edges.append((satellite_slot, station_slot, length))

    tail, head, capacity = np.array(edges, dtype=np.int32).T
    size = len(nodes) + 2
    flow = maximum_flow(csr_matrix((capacity, (tail, head)), shape=(size, size)), source, sink)
    visible_s = sum(min(demand_s, seconds) for seconds in seen_s.values())
    return ContactCapacity(total_demand, visible_s, int(flow.flow_value))
