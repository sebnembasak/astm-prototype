"""Conversion of Celestrak GP data in CSV form to the TLE lines kept in the catalogue.

The CSV form has no limit on catalogue numbers. The TLE lines hold five
characters, so numbers from 100000 on use the Alpha-5 notation there, which
SGP4 understands: a letter stands for the first two digits (``A0001`` is 100001).
"""

import csv
import io
import logging
import math
from datetime import datetime, timedelta, timezone
from typing import List, Mapping, Tuple

from processing.timeutil import parse_utc

logger = logging.getLogger(__name__)

# I and O are left out because they look like digits.
ALPHA5_LETTERS = "ABCDEFGHJKLMNPQRSTUVWXYZ"
MAX_CATALOGUE_NUMBER = 339_999

TleRecord = Tuple[str, str, str]


def encode_catalogue_number(norad_id: int) -> str:
    """Five-character TLE field for a catalogue number.

    Raises:
        ValueError: If the number does not fit, even in Alpha-5.
    """
    if not 0 < norad_id <= MAX_CATALOGUE_NUMBER:
        raise ValueError(f"catalogue number {norad_id} does not fit in a TLE")
    if norad_id < 100_000:
        return f"{norad_id:05d}"
    leading, rest = divmod(norad_id, 10_000)
    return f"{ALPHA5_LETTERS[leading - 10]}{rest:04d}"


def decode_catalogue_number(field: str) -> int:
    """Catalogue number in a TLE field, the inverse of ``encode_catalogue_number``."""
    if field[0] in ALPHA5_LETTERS:
        return (ALPHA5_LETTERS.index(field[0]) + 10) * 10_000 + int(field[1:])
    return int(field)


def tle_epoch(line1: str) -> datetime:
    """UTC epoch of a TLE line 1."""
    yy = int(line1[18:20])
    year = 2000 + yy if yy < 57 else 1900 + yy
    return datetime(year, 1, 1, tzinfo=timezone.utc) + timedelta(days=float(line1[20:32]) - 1)


def _checksum(line: str) -> int:
    return sum(int(c) if c.isdigit() else c == "-" for c in line) % 10


def _angle(degrees: float) -> str:
    # Rounding can turn 359.99999 into 360.
    return f"{round(degrees, 4) % 360:8.4f}"


def _exponential(value: float) -> str:
    """Eight-character TLE notation with an implied decimal point: ``13146-3`` is 0.13146e-3."""
    mantissa, exponent = f"{abs(value):.4e}".split("e")
    power = int(exponent) + 1
    if value == 0 or power < -9:
        return " 00000+0"
    if power > 9:
        raise ValueError(f"{value} does not fit in a TLE")
    return f"{'-' if value < 0 else ' '}{mantissa.replace('.', '')}{power:+d}"


def _first_derivative(value: float) -> str:
    if abs(value) >= 0.999999995:
        raise ValueError(f"mean motion derivative {value} does not fit in a TLE")
    return f"{'-' if value < 0 else ' '}{abs(value):.8f}".replace("0.", ".", 1)


def _to_tle(row: Mapping[str, str]) -> TleRecord:
    def number(field: str, low: float = -math.inf, high: float = math.inf) -> float:
        value = float(row[field])
        if not (math.isfinite(value) and low <= value <= high):
            raise ValueError(f"{field} is {row[field]}")
        return value

    catalogue_number = encode_catalogue_number(int(row["NORAD_CAT_ID"]))
    epoch = parse_utc(row["EPOCH"])
    day_of_year = (epoch - datetime(epoch.year, 1, 1, tzinfo=timezone.utc)) / timedelta(days=1) + 1
    # 1998-067A is written as 98067A.
    designator = row["OBJECT_ID"].replace("-", "")[2:]
    eccentricity = f"{number('ECCENTRICITY', 0, 0.9999999):.7f}"[2:]

    line1 = (
        f"1 {catalogue_number}{row['CLASSIFICATION_TYPE'] or 'U'} {designator:<8} "
        f"{epoch.year % 100:02d}{day_of_year:012.8f} {_first_derivative(number('MEAN_MOTION_DOT'))} "
        f"{_exponential(number('MEAN_MOTION_DDOT'))} {_exponential(number('BSTAR'))} "
        f"{int(row['EPHEMERIS_TYPE'])} {int(row['ELEMENT_SET_NO']) % 10_000:4d}"
    )
    line2 = (
        f"2 {catalogue_number} {number('INCLINATION', 0, 180):8.4f} {_angle(number('RA_OF_ASC_NODE'))} "
        f"{eccentricity} {_angle(number('ARG_OF_PERICENTER'))} {_angle(number('MEAN_ANOMALY'))} "
        f"{number('MEAN_MOTION', 0.001, 20):11.8f}{int(row['REV_AT_EPOCH']) % 100_000:5d}"
    )
    if len(line1) != 68 or len(line2) != 68:
        raise ValueError("a field is wider than its TLE column")
    return row["OBJECT_NAME"].strip(), f"{line1}{_checksum(line1)}", f"{line2}{_checksum(line2)}"


def parse_gp_csv(text: str) -> Tuple[List[TleRecord], int]:
    """Read Celestrak's CSV; one broken row does not affect the others.

    Returns:
        ``(name, line1, line2)`` of the valid rows and the number of rejected ones.
    """
    records: List[TleRecord] = []
    rejected = 0
    for row in csv.DictReader(io.StringIO(text)):
        try:
            records.append(_to_tle(row))
        # A truncated row has None in its missing fields; an unrelated text lacks the fields.
        except (KeyError, TypeError, AttributeError, ValueError) as e:
            rejected += 1
            logger.debug("Rejected GP row %s: %r", row.get("NORAD_CAT_ID"), e)
    return records, rejected
