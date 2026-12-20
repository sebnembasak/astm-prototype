from typing import Dict, List, Tuple

import numpy as np
from scipy.spatial import cKDTree

Vec3 = Tuple[float, float, float]


def build_kdtree(states: Dict[int, Vec3]) -> cKDTree:
    """KD-tree over the given positions, in dictionary order."""
    return cKDTree(np.array(list(states.values())))


def prune_pairs(states: Dict[int, Vec3], radius_km: float = 100.0) -> List[Tuple[int, int]]:
    """Unordered id pairs whose positions lie within ``radius_km`` of each other.

    Uses a KD-tree, so the cost is O(N log N) instead of the O(N²) of a
    brute-force comparison. All positions must share the same reference frame.

    Args:
        states: Mapping of satellite id to position ``(x, y, z)`` in km.
        radius_km: Search radius.

    Returns:
        Pairs ``(id_a, id_b)``, each reported once.
    """
    if len(states) < 2:
        return []

    sat_ids = list(states.keys())
    positions = np.array([states[s] for s in sat_ids])
    if positions.ndim != 2 or positions.shape[0] < 2:
        return []

    tree = cKDTree(positions)
    pairs = set()
    for i, pos in enumerate(positions):
        for j in tree.query_ball_point(pos, r=radius_km):
            if j > i:
                pairs.add((sat_ids[i], sat_ids[j]))
    return list(pairs)
