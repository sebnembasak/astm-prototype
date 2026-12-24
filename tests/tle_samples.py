"""Real catalogue TLEs and helpers for building synthetic catalogue entries."""
import csv
import io
from datetime import datetime, timezone

from sgp4.api import Satrec
from sgp4.exporter import export_omm

CSV_FIELDS = (
    "OBJECT_NAME", "OBJECT_ID", "EPOCH", "MEAN_MOTION", "ECCENTRICITY", "INCLINATION", "RA_OF_ASC_NODE",
    "ARG_OF_PERICENTER", "MEAN_ANOMALY", "EPHEMERIS_TYPE", "CLASSIFICATION_TYPE", "NORAD_CAT_ID",
    "ELEMENT_SET_NO", "REV_AT_EPOCH", "BSTAR", "MEAN_MOTION_DOT", "MEAN_MOTION_DDOT",
)

ISS = (
    "ISS (ZARYA)",
    "1 25544U 98067A   26182.12120860  .00006925  00000+0  13146-3 0  9998",
    "2 25544  51.6311 231.1150 0004254 253.5517 106.5005 15.49499881573915",
)
GOES_16 = (
    "GOES 16",
    "1 41866U 16071A   26182.18169632 -.00000081  00000+0  00000+0 0  9993",
    "2 41866   0.3742  85.5173 0000590  24.6634 129.7792  1.00272074 35245",
)
ISS_EPOCH = datetime(2026, 7, 1, 3, 0, tzinfo=timezone.utc)


def tle_checksum(line: str) -> str:
    total = sum(int(c) if c.isdigit() else 1 if c == "-" else 0 for c in line[:68])
    return str(total % 10)


def with_norad_id(tle, norad_id: int, name: str):
    """Return a copy of ``tle`` under another five-digit catalogue number with valid checksums."""
    _, line1, line2 = tle
    line1 = f"{line1[:2]}{norad_id:05d}{line1[7:68]}"
    line2 = f"{line2[:2]}{norad_id:05d}{line2[7:68]}"
    return name, line1 + tle_checksum(line1), line2 + tle_checksum(line2)


def as_csv(*tles) -> str:
    """The given TLEs in the CSV form that Celestrak serves."""
    file = io.StringIO()
    writer = csv.writer(file, lineterminator="\n")
    writer.writerow(CSV_FIELDS)
    for name, line1, line2 in tles:
        fields = export_omm(Satrec.twoline2rv(line1, line2), name)
        writer.writerow([fields[field] for field in CSV_FIELDS])
    return file.getvalue()


def with_elements(tle, epoch=None, bstar=None, inclination_deg=None, mean_motion=None):
    """Return a copy of ``tle`` with the given elements replaced and valid checksums.

    ``epoch`` and ``bstar`` use the TLE's own notation, e.g. ``26183.5`` and ``"13146-3"``.
    """
    name, line1, line2 = tle
    if epoch is not None:
        line1 = f"{line1[:18]}{epoch:014.8f}{line1[32:]}"
    if bstar is not None:
        line1 = f"{line1[:53]}{bstar:>8}{line1[61:]}"
    if inclination_deg is not None:
        line2 = f"{line2[:8]}{inclination_deg:8.4f}{line2[16:]}"
    if mean_motion is not None:
        line2 = f"{line2[:52]}{mean_motion:11.8f}{line2[63:]}"
    return name, line1[:68] + tle_checksum(line1), line2[:68] + tle_checksum(line2)
