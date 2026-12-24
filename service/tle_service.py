import logging
from datetime import timedelta
from typing import Any, Callable, Dict, List, NamedTuple, Optional, Sequence, Tuple

from sgp4.api import Satrec

from backend.models.db import connection
from backend.repositories import fetch_log, satellites
from ground_scheduling_config import (
    ORBIT_FILTER_ALTITUDE_RANGE_KM,
    ORBIT_FILTER_INCLINATION_RANGE_DEG,
    REFERENCE_ORBIT_ALTITUDE_KM,
    REFERENCE_ORBIT_INCLINATION_DEG,
)
from ingest.tle_fetcher import CELESTRAK_GROUPS, IngestReport, fetch_and_store
from processing.errors import InvalidTleError
from processing.orbital_elements import MeanElements
from processing.propagator import tle_to_satrec
from processing.timeutil import parse_utc, utc_now

logger = logging.getLogger(__name__)

# SGP4 errors grow by kilometres per day in LEO, past the distances screened for.
MAX_TLE_AGE = timedelta(days=3)


class CatalogueSatellite(NamedTuple):
    """Catalogue entry ready for propagation."""
    norad_id: int
    name: str
    satrec: Satrec


def _with_elements(row: Dict[str, Any]) -> Dict[str, Any]:
    """Add the orbital elements of its TLE to a catalogue row, unless the TLE is invalid."""
    try:
        elements = MeanElements.from_satrec(tle_to_satrec(row["line1"], row["line2"]))
    except InvalidTleError:
        return row
    return {
        **row,
        "regime": elements.regime,
        "perigee_km": elements.perigee_km,
        "apogee_km": elements.apogee_km,
        "inclination_deg": elements.inclination_deg,
        "period_min": elements.period_min,
    }


class TleService:
    """Read and refresh access to the TLE catalogue."""

    def __init__(self, fetch: Callable[[], IngestReport] = fetch_and_store):
        """``fetch`` downloads and stores the due TLE groups."""
        self._fetch = fetch

    def update_tles_from_source(self) -> IngestReport:
        """Refresh the catalogue from every Celestrak group that is due.

        Raises:
            TleIngestError: If no group could be refreshed.
        """
        return self._fetch()

    def is_older_than(self, limit: timedelta) -> bool:
        """Whether any Celestrak group was not refreshed within ``limit``."""
        with connection() as conn:
            refreshed = fetch_log.success_times(conn)
        oldest_allowed = utc_now() - limit
        times = [refreshed.get(group) for group in CELESTRAK_GROUPS]
        return any(time is None or parse_utc(time) < oldest_allowed for time in times)

    def list_satellites(self, limit: int, offset: int) -> Tuple[List[Dict[str, Any]], int]:
        """Return one page of the catalogue with orbital elements, ordered by name, and the total count."""
        with connection() as conn:
            rows, total = satellites.list_page(conn, limit, offset), satellites.count(conn)
        return [_with_elements(row) for row in rows], total

    def get_all_tles(self) -> List[Dict[str, Any]]:
        """Return every catalogued TLE without pagination, ordered by NORAD id."""
        with connection() as conn:
            return satellites.list_all(conn)

    def get_satellites_by_orbit_profile(
            self,
            limit: int = 100,
            inclination_range_deg: Tuple[float, float] = ORBIT_FILTER_INCLINATION_RANGE_DEG,
            altitude_range_km: Tuple[float, float] = ORBIT_FILTER_ALTITUDE_RANGE_KM,
            target_altitude_km: float = REFERENCE_ORBIT_ALTITUDE_KM,
            target_inclination_deg: float = REFERENCE_ORBIT_INCLINATION_DEG,
            always_include: Sequence[int] = (),
    ) -> List[CatalogueSatellite]:
        """Return up to ``limit`` objects inside an inclination/altitude band, closest to the target profile first.

        Distance to the target is the Euclidean norm of altitude and inclination
        offsets, each normalised by its band width, so the first rows are the
        most representative of the reference orbit. Objects whose NORAD id is in
        ``always_include`` come first, whatever their orbit and the limit.
        """
        inc_min, inc_max = inclination_range_deg
        alt_min, alt_max = altitude_range_km
        required = set(always_include)

        included: List[CatalogueSatellite] = []
        candidates: List[Tuple[float, CatalogueSatellite]] = []
        skipped = 0
        for row in self.get_all_tles():
            try:
                satrec = tle_to_satrec(row["line1"], row["line2"])
            except InvalidTleError:
                skipped += 1
                continue
            satellite = CatalogueSatellite(row["norad_id"], row["sat_name"], satrec)
            if satellite.norad_id in required:
                included.append(satellite)
                continue
            elements = MeanElements.from_satrec(satrec)
            inc_deg, alt_km = elements.inclination_deg, elements.mean_altitude_km
            if not (inc_min <= inc_deg <= inc_max and alt_min <= alt_km <= alt_max):
                continue
            distance = (
                ((alt_km - target_altitude_km) / (alt_max - alt_min)) ** 2
                + ((inc_deg - target_inclination_deg) / (inc_max - inc_min)) ** 2
            )
            candidates.append((distance, satellite))

        if skipped:
            logger.warning("Skipped %d catalogue entries with an invalid TLE", skipped)
        candidates.sort(key=lambda pair: pair[0])
        remaining = max(0, limit - len(included))
        return included + [satellite for _, satellite in candidates[:remaining]]

    def get_total_count(self) -> int:
        """Return the number of catalogued objects."""
        with connection() as conn:
            return satellites.count(conn)

    def get_revision(self) -> Tuple[int, Optional[str]]:
        """Return a value that changes whenever the catalogue is refreshed."""
        with connection() as conn:
            return satellites.revision(conn)

    def search_satellites(self, query: str, limit: int, offset: int) -> Tuple[List[Dict[str, Any]], int]:
        """Search by part of the name or by NORAD id; same rows as ``list_satellites``."""
        with connection() as conn:
            rows, total = satellites.search(conn, query, limit, offset)
        return [_with_elements(row) for row in rows], total

    def get_satellite(self, norad_id: int) -> Optional[Dict[str, Any]]:
        """Return the catalogue row for ``norad_id`` with its orbital elements, or ``None``."""
        with connection() as conn:
            row = satellites.get(conn, norad_id)
        return _with_elements(row) if row else None

    def get_tle_history(self, norad_id: int) -> List[Dict[str, Any]]:
        """Return archived TLEs followed by the current one, in ascending epoch order."""
        with connection() as conn:
            sat = satellites.get(conn, norad_id)
            if sat is None:
                return []
            history = satellites.list_history(conn, sat["norad_id"])

        return [*history, {**sat, "archived_at": None}]

    def get_satrec(self, norad_id: int):
        """Return the SGP4 record for ``norad_id``, or ``None``."""
        sat_data = self.get_satellite(norad_id)
        if not sat_data:
            return None
        return tle_to_satrec(sat_data["line1"], sat_data["line2"])
