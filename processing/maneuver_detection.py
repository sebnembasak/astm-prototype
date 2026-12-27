"""Maneuver detection from the archived TLEs of one satellite."""

import math
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
from sgp4.api import Satrec

from processing.errors import InvalidTleError
from processing.orbital_elements import EARTH_MU_KM3_S2, EARTH_RADIUS_KM
from processing.propagator import tle_to_satrec

# Smallest detectable burns, set above the differences measured on rocket bodies
# and debris, which cannot maneuver. The noise grows over longer epoch gaps.
TANGENTIAL_FLOOR_M_S = 0.06
NORMAL_FLOOR_M_S = 0.5
FLOOR_GAP_DAYS = 7.0
# Over a longer gap the predicted effect of drag is too uncertain to compare two TLEs.
MAX_GAP_DAYS = 14.0
# Share of the predicted decay that errors of the drag model may explain.
DRAG_MODEL_ERROR = 0.10
# Multiple of the satellite's own noise, as a normal standard deviation from the median.
NOISE_FACTOR = 5 * 1.4826
MIN_NOISE_SAMPLES = 2
PREDICTION_POINTS = 25


@dataclass
class ManeuverDetection:
    """Orbit change between two consecutive TLEs that natural forces do not explain."""
    epoch_before: str
    epoch_after: str
    dt_hours: float
    delta_semi_major_km: float
    delta_inclination_deg: float
    delta_eccentricity: float
    maneuver_type: str
    confidence: float
    estimated_dv_m_s: float


@dataclass
class _ElementChange:
    epoch_before: str
    epoch_after: str
    dt_days: float
    residual: np.ndarray  # Semi-major axis (km), inclination (deg) and eccentricity.
    tangential_m_s: float
    normal_m_s: float
    decay_m_s: float


def _mean_elements(satrec: Satrec, jd: float) -> np.ndarray:
    """SGP4 mean elements at ``jd``, including the secular effect of drag, the Sun and the Moon."""
    error, _, _ = satrec.sgp4(math.floor(jd), jd % 1)
    if error:
        raise InvalidTleError(f"SGP4 error {error}")
    return np.array([satrec.am * satrec.radiusearthkm, math.degrees(satrec.im), satrec.em])


def _unexplained_change(before: Dict[str, Any], after: Dict[str, Any]) -> Optional[_ElementChange]:
    """Compare two TLEs after removing the change that SGP4 predicts.

    The earlier TLE is propagated forward and the later one backward. An error
    in the drag term has opposite signs in the two comparisons and a maneuver
    the same sign, so only the change that both agree on is kept.

    Returns:
        The change, or ``None`` if the epochs are not increasing, too far apart, or a TLE is unusable.
    """
    try:
        satrec1 = tle_to_satrec(before["line1"], before["line2"])
        satrec2 = tle_to_satrec(after["line1"], after["line2"])
        jd1, jd2 = (satrec.jdsatepoch + satrec.jdsatepochF for satrec in (satrec1, satrec2))
        if not 0 < jd2 - jd1 <= MAX_GAP_DAYS:
            return None
        start, end = _mean_elements(satrec1, jd1), _mean_elements(satrec2, jd2)
        predicted_end = _mean_elements(satrec1, jd2)
        forward = end - predicted_end
        backward = _mean_elements(satrec2, jd1) - start
    except InvalidTleError:
        return None

    agreed = np.where(forward * backward > 0, np.sign(forward) * np.minimum(abs(forward), abs(backward)), 0.0)

    # Circular orbit: dv = v/2 * da/a along the track, v * di across it.
    semi_major = start[0]
    speed_m_s = math.sqrt(EARTH_MU_KM3_S2 / semi_major) * 1000
    m_s_per_km = speed_m_s / (2 * semi_major)
    return _ElementChange(
        epoch_before=before["epoch"],
        epoch_after=after["epoch"],
        dt_days=jd2 - jd1,
        residual=agreed,
        tangential_m_s=float(m_s_per_km * abs(agreed[0])),
        normal_m_s=float(speed_m_s * math.radians(abs(agreed[1]))),
        decay_m_s=float(m_s_per_km * abs(predicted_end[0] - start[0])),
    )


def mean_altitude_km(tle: Dict[str, Any]) -> float:
    """Mean altitude at the TLE epoch, from the elements that the detection compares."""
    satrec = tle_to_satrec(tle["line1"], tle["line2"])
    return float(_mean_elements(satrec, satrec.jdsatepoch + satrec.jdsatepochF)[0]) - EARTH_RADIUS_KM


def predicted_altitudes(before: Dict[str, Any], after: Dict[str, Any]) -> List[Tuple[datetime, float]]:
    """Mean altitudes (km) between two TLE epochs if only natural forces had acted on the earlier orbit."""
    satrec = tle_to_satrec(before["line1"], before["line2"])
    start = datetime.fromisoformat(before["epoch"])
    span = datetime.fromisoformat(after["epoch"]) - start
    offsets: List[timedelta] = [span * i / (PREDICTION_POINTS - 1) for i in range(PREDICTION_POINTS)]
    epoch_jd = satrec.jdsatepoch + satrec.jdsatepochF
    return [
        (start + offset, float(_mean_elements(satrec, epoch_jd + offset / timedelta(days=1))[0]) - EARTH_RADIUS_KM)
        for offset in offsets
    ]


def detect_maneuvers(history: Sequence[Dict[str, Any]]) -> List[ManeuverDetection]:
    """Find the maneuvers in the TLE history of one satellite.

    A change counts as a maneuver when it exceeds the noise floor, the
    uncertainty of the predicted decay and the usual scatter of this satellite.

    Args:
        history: TLE rows with ``line1``, ``line2`` and ``epoch``, oldest first.
    """
    pairs = (_unexplained_change(before, after) for before, after in zip(history, history[1:]))
    changes = [change for change in pairs if change is not None]

    detections = []
    for index, change in enumerate(changes):
        others = changes[:index] + changes[index + 1:]
        gap_factor = max(1.0, change.dt_days / FLOOR_GAP_DAYS)

        def significance(value: float, floor: float, other_values: List[float]) -> float:
            noise = NOISE_FACTOR * float(np.median(other_values)) if len(other_values) >= MIN_NOISE_SAMPLES else 0.0
            return value / max(floor * gap_factor, DRAG_MODEL_ERROR * change.decay_m_s, noise)

        tangential = significance(
            change.tangential_m_s, TANGENTIAL_FLOOR_M_S, [other.tangential_m_s for other in others],
        )
        normal = significance(change.normal_m_s, NORMAL_FLOOR_M_S, [other.normal_m_s for other in others])
        if max(tangential, normal) <= 1.0:
            continue

        if min(tangential, normal) > 1.0:
            maneuver_type = "COMBINED"
        else:
            maneuver_type = "ALTITUDE_CHANGE" if tangential > normal else "INCLINATION_CHANGE"
        delta_a, delta_i, delta_e = change.residual.tolist()
        detections.append(ManeuverDetection(
            epoch_before=change.epoch_before,
            epoch_after=change.epoch_after,
            dt_hours=change.dt_days * 24,
            delta_semi_major_km=delta_a,
            delta_inclination_deg=delta_i,
            delta_eccentricity=delta_e,
            maneuver_type=maneuver_type,
            confidence=min(1.0, max(tangential, normal) / 3),
            estimated_dv_m_s=math.hypot(
                change.tangential_m_s if tangential > 1.0 else 0.0,
                change.normal_m_s if normal > 1.0 else 0.0,
            ),
        ))
    return detections
