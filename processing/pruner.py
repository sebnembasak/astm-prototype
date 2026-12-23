"""Broad phase of conjunction screening: selects the pairs worth refining."""

from datetime import datetime, timedelta
from typing import List, NamedTuple, Sequence

import numpy as np
from scipy.spatial import cKDTree
from sgp4.api import Satrec, SatrecArray

from processing.conjunction import FORMATION_DISTANCE_KM, FORMATION_REL_VELOCITY_KM_S, MONITORING_THRESHOLD_KM
from processing.propagator import utc_dt_to_jd

SAMPLE_STEP_S = 30.0
MAX_REL_VELOCITY_KM_S = 20.0  # Above any encounter speed of bound Earth orbits near LEO.
LINEARISATION_MARGIN_KM = 1.0
SLOW_PAIR_MARGIN = 1.5

# A pair that meets between two samples is at most this far apart at the nearest one.
SEARCH_RADIUS_KM = FORMATION_DISTANCE_KM + LINEARISATION_MARGIN_KM + MAX_REL_VELOCITY_KM_S * SAMPLE_STEP_S / 2


class Candidate(NamedTuple):
    """Indices of two objects and their estimated closest approach in seconds after the epoch."""
    first: int
    second: int
    tca_offset_s: float


def _close_pairs_at(
        r: np.ndarray, v: np.ndarray, valid: np.ndarray, earliest_s: float, latest_s: float,
) -> np.ndarray:
    """Rows ``(first, second, seconds to closest approach, miss km)`` around one sample.

    The approach is searched between ``earliest_s`` and ``latest_s`` from the sample.
    Relative motion is taken as linear, which holds within half a sample step
    because nearby objects experience almost the same gravity.
    """
    pairs = valid[cKDTree(r[valid]).query_pairs(SEARCH_RADIUS_KM, output_type="ndarray")]
    first, second = pairs.T
    dr, dv = r[second] - r[first], v[second] - v[first]
    speed_sq = np.einsum("ij,ij->i", dv, dv)

    offset = -np.einsum("ij,ij->i", dr, dv) / np.maximum(speed_sq, 1e-12)
    offset = np.clip(offset, earliest_s, latest_s)
    miss = np.linalg.norm(dr + dv * offset[:, np.newaxis], axis=1)

    slow = speed_sq < (SLOW_PAIR_MARGIN * FORMATION_REL_VELOCITY_KM_S) ** 2
    limit = np.where(slow, FORMATION_DISTANCE_KM, MONITORING_THRESHOLD_KM) + LINEARISATION_MARGIN_KM
    keep = miss < limit
    return np.column_stack([first, second, offset, miss])[keep]


def find_candidates(satrecs: Sequence[Satrec], epoch: datetime, window_s: float) -> List[Candidate]:
    """Pairs that come within screening distance at any time in ``[epoch, epoch + window_s]``.

    Positions are sampled over the whole window, so fast encounters far from
    the epoch are found as well. Each pair is returned once, at its closest
    approach. Objects are ignored at the samples where SGP4 fails for them.
    """
    satellites = SatrecArray(satrecs)
    found = []
    for sample_s in np.append(np.arange(0.0, window_s, SAMPLE_STEP_S), window_s):
        jd, fraction = utc_dt_to_jd(epoch + timedelta(seconds=float(sample_s)))
        errors, r, v = satellites.sgp4(np.array([jd]), np.array([fraction]))
        valid = np.flatnonzero(errors[:, 0] == 0)
        if len(valid) < 2:
            continue
        close = _close_pairs_at(
            r[:, 0], v[:, 0], valid,
            earliest_s=max(-SAMPLE_STEP_S / 2, -sample_s),
            latest_s=min(SAMPLE_STEP_S / 2, window_s - sample_s),
        )
        close[:, 2] += sample_s
        found.append(close)

    if not found:
        return []
    approaches = np.vstack(found)
    approaches = approaches[np.argsort(approaches[:, 3], kind="stable")]
    _, closest = np.unique(approaches[:, :2], axis=0, return_index=True)
    return [Candidate(int(a), int(b), float(offset)) for a, b, offset, _ in approaches[closest]]
