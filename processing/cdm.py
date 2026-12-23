"""Conjunction Data Message in KVN format, as defined by CCSDS 508.0-B-1."""

from dataclasses import dataclass
from datetime import datetime
from typing import List, Optional

import numpy as np

from processing.collision_probability import COMBINED_RADIUS_KM, rtn_axes, tle_position_sigmas
from processing.coord_utils import teme_to_gcrf
from processing.object_type import object_type
from processing.timeutil import as_utc

ORIGINATOR = "ASTM-PROTOTYPE"

_OBJECT_TYPES = {
    "PAYLOAD": "PAYLOAD",
    "ROCKET_BODY": "ROCKET BODY",
    "DEBRIS": "DEBRIS",
    "UNIDENTIFIED": "UNKNOWN",
}
_COVARIANCE_AXES = ("R", "T", "N", "RDOT", "TDOT", "NDOT")


@dataclass(frozen=True)
class CdmObject:
    """One object of a conjunction; the state is TEME at the closest approach."""
    norad_id: int
    name: str
    international_designator: str  # As in a TLE, e.g. "98067A".
    tle_epoch: datetime
    r_km: np.ndarray
    v_km_s: np.ndarray


def format_cdm(
        object1: CdmObject, object2: CdmObject, tca: datetime, created_at: datetime,
        collision_probability: Optional[float],
) -> str:
    """Write the message; keywords appear in the order fixed by the standard."""
    axes = rtn_axes(object1.r_km, object1.v_km_s)
    position_m = axes @ (object2.r_km - object1.r_km) * 1000
    velocity_m_s = axes @ (object2.v_km_s - object1.v_km_s) * 1000

    lines = [
        _line("CCSDS_CDM_VERS", "1.0"),
        _line("CREATION_DATE", _time(created_at)),
        _line("ORIGINATOR", ORIGINATOR),
        _line("MESSAGE_ID", message_id(object1.norad_id, object2.norad_id, created_at)),
        "COMMENT Predicted from public TLEs with SGP4. Not suitable for operational decisions.",
        f"COMMENT Assumed sum of both object radii: {COMBINED_RADIUS_KM * 1000:g} m",
        _line("TCA", _time(tca)),
        _line("MISS_DISTANCE", f"{np.linalg.norm(position_m):.3f}", "m"),
        _line("RELATIVE_SPEED", f"{np.linalg.norm(velocity_m_s):.3f}", "m/s"),
        *(_line(f"RELATIVE_POSITION_{axis}", f"{value:.3f}", "m") for axis, value in zip("RTN", position_m)),
        *(_line(f"RELATIVE_VELOCITY_{axis}", f"{value:.3f}", "m/s") for axis, value in zip("RTN", velocity_m_s)),
    ]
    if collision_probability is not None:
        lines += [
            _line("COLLISION_PROBABILITY", f"{collision_probability:.6E}"),
            _line("COLLISION_PROBABILITY_METHOD", "CHAN-1997"),
        ]
    lines += _object_lines("OBJECT1", object1, tca) + _object_lines("OBJECT2", object2, tca)
    return "\n".join(lines) + "\n"


def message_id(norad_id1: int, norad_id2: int, created_at: datetime) -> str:
    return f"{as_utc(created_at):%Y%m%dT%H%M%S}-{norad_id1}-{norad_id2}"


def _object_lines(label: str, obj: CdmObject, tca: datetime) -> List[str]:
    kind = object_type(obj.name)
    r_km, v_km_s = teme_to_gcrf(obj.r_km, obj.v_km_s, tca)
    age_days = (tca - obj.tle_epoch).total_seconds() / 86400
    return [
        _line("OBJECT", label),
        _line("OBJECT_DESIGNATOR", str(obj.norad_id)),
        _line("CATALOG_NAME", "SATCAT"),
        _line("OBJECT_NAME", obj.name.upper()),
        _line("INTERNATIONAL_DESIGNATOR", _full_designator(obj.international_designator)),
        _line("OBJECT_TYPE", _OBJECT_TYPES[kind]),
        _line("EPHEMERIS_NAME", f"TLE {obj.norad_id} {_time(obj.tle_epoch)}"),
        _line("COVARIANCE_METHOD", "DEFAULT"),
        _line("MANEUVERABLE", "NO" if kind in ("ROCKET_BODY", "DEBRIS") else "N/A"),
        _line("REF_FRAME", "GCRF"),
        *(_line(axis, f"{value:.6f}", "km") for axis, value in zip("XYZ", r_km)),
        *(_line(f"{axis}_DOT", f"{value:.9f}", "km/s") for axis, value in zip("XYZ", v_km_s)),
        "COMMENT Position variances are assumed from the TLE age. Velocity variances are not available (zero).",
        *_covariance_lines(tle_position_sigmas(obj.r_km, age_days) * 1000),
    ]


def _covariance_lines(position_sigmas_m: np.ndarray) -> List[str]:
    """Lower triangle of the 6x6 covariance.

    All elements are obligatory; the standard discounts rows whose diagonal is zero.
    """
    covariance = np.diag([*position_sigmas_m ** 2, 0.0, 0.0, 0.0])
    lines = []
    for row, row_axis in enumerate(_COVARIANCE_AXES):
        for column, column_axis in enumerate(_COVARIANCE_AXES[:row + 1]):
            rates = (row >= 3) + (column >= 3)
            unit = ("m**2", "m**2/s", "m**2/s**2")[rates]
            lines.append(_line(f"C{row_axis}_{column_axis}", f"{covariance[row, column]:.6E}", unit))
    return lines


def _full_designator(tle_designator: str) -> str:
    """``98067A`` gives ``1998-067A``."""
    designator = tle_designator.strip()
    if not designator:
        return "UNKNOWN"
    century = "19" if int(designator[:2]) >= 57 else "20"
    return f"{century}{designator[:2]}-{designator[2:]}"


def _time(value: datetime) -> str:
    return as_utc(value).replace(tzinfo=None).isoformat(timespec="milliseconds")


def _line(keyword: str, value: str, unit: Optional[str] = None) -> str:
    return f"{keyword:<28} = {value}" + (f" [{unit}]" if unit else "")
