import logging
from typing import List, Optional, Dict, Any, Tuple
from backend.models.db import get_conn
from ingest.tle_fetcher import IngestReport, fetch_and_store
from processing.errors import InvalidTleError
from processing.propagator import tle_to_satrec, orbit_params_from_tle
from ground_scheduling_config import (
    REFERENCE_ORBIT_ALTITUDE_KM,
    REFERENCE_ORBIT_INCLINATION_DEG,
    ORBIT_FILTER_INCLINATION_RANGE_DEG,
    ORBIT_FILTER_ALTITUDE_RANGE_KM,
)

logger = logging.getLogger(__name__)


class TleService:
    """Read and refresh access to the TLE catalogue."""

    def update_tles_from_source(self) -> IngestReport:
        """Refresh the catalogue from every Celestrak group that is due.

        Raises:
            TleIngestError: If no group could be refreshed.
        """
        return fetch_and_store()

    def list_satellites(self, limit: int, offset: int) -> Tuple[List[Dict[str, Any]], int]:
        """Return one page of the catalogue ordered by name, together with the total count."""
        conn = get_conn()
        try:
            total = conn.execute("SELECT COUNT(*) FROM raw_tles").fetchone()[0]
            rows = conn.execute(
                "SELECT id, sat_name, epoch, source, fetched_at FROM raw_tles ORDER BY sat_name LIMIT ? OFFSET ?",
                (limit, offset),
            ).fetchall()
        finally:
            conn.close()
        return [dict(row) for row in rows], total

    def get_all_tles(self) -> List[Dict[str, Any]]:
        """Return every catalogued TLE without pagination, ordered by row id."""
        conn = get_conn()
        try:
            rows = conn.execute(
                "SELECT id, norad_id, sat_name, line1, line2, epoch FROM raw_tles ORDER BY id"
            ).fetchall()
        finally:
            conn.close()
        return [dict(row) for row in rows]

    def get_satellites_by_orbit_profile(
            self,
            limit: int = 100,
            inclination_range_deg: Tuple[float, float] = ORBIT_FILTER_INCLINATION_RANGE_DEG,
            altitude_range_km: Tuple[float, float] = ORBIT_FILTER_ALTITUDE_RANGE_KM,
            target_altitude_km: float = REFERENCE_ORBIT_ALTITUDE_KM,
            target_inclination_deg: float = REFERENCE_ORBIT_INCLINATION_DEG,
    ) -> List[Dict[str, Any]]:
        """Return catalogue objects inside an inclination/altitude band, closest to the target profile first.

        Distance to the target is the Euclidean norm of altitude and inclination
        offsets, each normalised by its band width, so the first ``limit`` rows
        are the most representative of the reference orbit.
        """
        conn = get_conn()
        cur = conn.cursor()
        cur.execute("SELECT id, sat_name, epoch, source, fetched_at, line1, line2 FROM raw_tles")
        rows = [dict(row) for row in cur.fetchall()]
        conn.close()

        inc_min, inc_max = inclination_range_deg
        alt_min, alt_max = altitude_range_km

        candidates = []
        skipped = 0
        for row in rows:
            try:
                inc_deg, alt_km = orbit_params_from_tle(row["line1"], row["line2"])
            except InvalidTleError:
                skipped += 1
                continue
            if not (inc_min <= inc_deg <= inc_max and alt_min <= alt_km <= alt_max):
                continue
            distance = (
                ((alt_km - target_altitude_km) / (alt_max - alt_min)) ** 2
                + ((inc_deg - target_inclination_deg) / (inc_max - inc_min)) ** 2
            )
            row["inclination_deg"] = inc_deg
            row["altitude_km"] = alt_km
            candidates.append((distance, row))

        if skipped:
            logger.warning("Skipped %d catalogue entries with an invalid TLE", skipped)
        candidates.sort(key=lambda pair: pair[0])
        return [row for _, row in candidates[:limit]]

    def get_total_count(self) -> int:
        """Return the number of catalogued objects."""
        conn = get_conn()
        cur = conn.cursor()
        try:
            cur.execute("SELECT COUNT(*) FROM raw_tles")
            return cur.fetchone()[0]
        finally:
            conn.close()

    def search_satellites(self, query: str, limit: int, offset: int) -> Tuple[List[Dict[str, Any]], int]:
        """Case-insensitive substring search on satellite names."""
        pattern = "%" + query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        conn = get_conn()
        try:
            total = conn.execute(
                "SELECT COUNT(*) FROM raw_tles WHERE sat_name LIKE ? ESCAPE '\\'", (pattern,)
            ).fetchone()[0]
            rows = conn.execute(
                "SELECT id, sat_name, epoch, source FROM raw_tles WHERE sat_name LIKE ? ESCAPE '\\' "
                "ORDER BY sat_name LIMIT ? OFFSET ?",
                (pattern, limit, offset),
            ).fetchall()
        finally:
            conn.close()
        return [dict(row) for row in rows], total

    def get_satellite_by_id(self, sat_id: int) -> Optional[Dict[str, Any]]:
        """Return the catalogue row for ``sat_id``, or ``None``."""
        conn = get_conn()
        cur = conn.cursor()
        cur.execute("SELECT * FROM raw_tles WHERE id = ?", (sat_id,))
        row = cur.fetchone()
        conn.close()
        if row:
            return dict(row)
        return None

    def get_tle_history(self, sat_id: int) -> List[Dict[str, Any]]:
        """Return archived TLEs followed by the current one, in ascending epoch order."""
        sat = self.get_satellite_by_id(sat_id)
        if not sat:
            return []

        conn = get_conn()
        cur = conn.cursor()
        cur.execute("""
            SELECT norad_id, sat_name, line1, line2, epoch, source, fetched_at, archived_at
            FROM tle_history
            WHERE norad_id = ?
            ORDER BY epoch ASC
        """, (sat["norad_id"],))
        history = [dict(row) for row in cur.fetchall()]
        conn.close()

        history.append({
            "norad_id": sat["norad_id"],
            "sat_name": sat["sat_name"],
            "line1": sat["line1"],
            "line2": sat["line2"],
            "epoch": sat["epoch"],
            "source": sat["source"],
            "fetched_at": sat["fetched_at"],
            "archived_at": None,
        })
        return history

    def get_satrec_by_id(self, sat_id: int):
        """Return the SGP4 record for ``sat_id``, or ``None``."""
        sat_data = self.get_satellite_by_id(sat_id)
        if not sat_data:
            return None
        return tle_to_satrec(sat_data["line1"], sat_data["line2"])


tle_service = TleService()
