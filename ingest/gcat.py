"""Purpose, country and orbit of every payload in space, read from GCAT.

GCAT is the General Catalog of Artificial Space Objects by Jonathan McDowell,
https://planet4589.org/space/gcat, published under CC-BY 4.0.
"""

import csv
from typing import Dict, Iterable, Iterator, List, NamedTuple, Optional

import httpx

from processing.orbital_elements import EARTH_RADIUS_KM

GCAT_URL = "https://planet4589.org/space/gcat/tsv"
PAYLOADS_URL = f"{GCAT_URL}/cat/psatcat.tsv"
OBJECTS_URL = f"{GCAT_URL}/derived/currentcat.tsv"
REQUEST_TIMEOUT_S = 60.0
UNKNOWN = ("", "-")

OTHER_PURPOSE = "Other"
PURPOSES = {
    "AST": "Astronomy",
    "CAL": "Calibration",
    "COM": "Communications",
    "EOSCI": "Earth Science",
    "EW": "Early Warning",
    "GEOD": "Geodesy",
    "IMG": "Earth Observation",
    "IMG-R": "Earth Observation",
    "MET": "Meteorology",
    "MET-RO": "Meteorology",
    "NAV": "Navigation",
    "SCI": "Space Science",
    "SIG": "Signals Intelligence",
    "SS": "Spaceship",
    "TECH": "Technology",
}


class RegisteredPayload(NamedTuple):
    norad_id: int
    name: str
    purpose: str
    country: Optional[str]  # GCAT state code, e.g. "US" or "I-ESA".
    inclination_deg: Optional[float]
    eccentricity: Optional[float]
    period_min: Optional[float]


def _purpose(category: str) -> str:
    """Main purpose of a GCAT category: ``IMG/TECH`` has two, ``COM?`` is uncertain, ``SIG*`` has a secret orbit."""
    return PURPOSES.get(category.split("/")[0].rstrip("?*"), OTHER_PURPOSE)


def _rows(lines: Iterable[str]) -> Iterator[Dict[str, str]]:
    # Names contain unpaired quotation marks.
    reader = csv.reader(lines, delimiter="\t", quoting=csv.QUOTE_NONE)
    header = [name.lstrip("#").strip() for name in next(reader)]
    for values in reader:
        if values and not values[0].startswith("#"):
            yield dict(zip(header, map(str.strip, values)))


def _number(text: str) -> Optional[float]:
    try:
        return float(text)
    except ValueError:
        return None


def parse_registry(payload_lines: Iterable[str], object_lines: Iterable[str]) -> List[RegisteredPayload]:
    """Join the purposes of the payload catalogue with the objects that are still in space."""
    categories = {row["JCAT"]: row["Category"] for row in _rows(payload_lines) if row["Category"] not in UNKNOWN}
    payloads = []
    for row in _rows(object_lines):
        category = categories.get(row["JCAT"])
        # Only objects of the public catalogue have an "S" number, which is their NORAD id.
        if category is None or row["JCAT"][0] != "S" or row["DDate"] not in UNKNOWN:
            continue
        perigee, apogee, eccentricity = _number(row["Perigee"]), _number(row["Apogee"]), None
        if perigee is not None and apogee is not None:
            eccentricity = (apogee - perigee) / (apogee + perigee + 2 * EARTH_RADIUS_KM)
        payloads.append(RegisteredPayload(
            norad_id=int(row["JCAT"][1:]),
            name=row["Name"],
            purpose=_purpose(category),
            country=None if row["State"] in UNKNOWN else row["State"],
            inclination_deg=_number(row["Inc"]),
            eccentricity=eccentricity,
            period_min=_number(row["Period"]),
        ))
    return payloads


def fetch_registry(client: Optional[httpx.Client] = None) -> List[RegisteredPayload]:
    """Download the current registry.

    Raises:
        httpx.HTTPError: If GCAT cannot be reached.
        ValueError: If its files do not have the expected content.
    """
    with client or httpx.Client(timeout=REQUEST_TIMEOUT_S, follow_redirects=True) as http:
        with http.stream("GET", PAYLOADS_URL) as payloads, http.stream("GET", OBJECTS_URL) as objects:
            payloads.raise_for_status()
            objects.raise_for_status()
            try:
                registry = parse_registry(payloads.iter_lines(), objects.iter_lines())
            except (KeyError, StopIteration) as e:
                raise ValueError("GCAT has an unexpected format") from e
    if not registry:
        raise ValueError("GCAT lists no payloads")
    return registry
