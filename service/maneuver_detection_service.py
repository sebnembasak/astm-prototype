import logging
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from backend.models.db import get_conn
from processing.maneuver_detection import detect_maneuver
from service.errors import NotFoundError
from service.tle_service import tle_service

logger = logging.getLogger(__name__)


class ManeuverDetectionService:
    """Maneuver detection over archived TLE histories."""

    def detect_for_satellite(self, sat_id: int) -> List[Dict[str, Any]]:
        """Return maneuvers detected between consecutive TLE epochs of one satellite."""
        sat = tle_service.get_satellite_by_id(sat_id)
        if not sat:
            return []

        history = tle_service.get_tle_history(sat_id)
        results = []
        for tle_before, tle_after in zip(history, history[1:]):
            detection = detect_maneuver(tle_before, tle_after)
            if detection is None or not detection.is_maneuver:
                continue

            event = vars(detection).copy()
            event["norad_id"] = sat["norad_id"]
            event["sat_name"] = sat["sat_name"]
            results.append(event)

        return results

    def detect_all_satellites(self) -> int:
        """Scan every satellite with TLE history and store new maneuver events.

        Already stored epoch pairs are skipped by the table's unique index.

        Returns:
            Number of newly inserted events.
        """
        conn = get_conn()
        cur = conn.cursor()
        cur.execute("SELECT DISTINCT norad_id FROM tle_history")
        norad_ids = [row["norad_id"] for row in cur.fetchall()]

        new_count = 0
        now = datetime.now(timezone.utc).isoformat()

        for norad_id in norad_ids:
            cur.execute("SELECT id FROM raw_tles WHERE norad_id = ?", (norad_id,))
            row = cur.fetchone()
            if not row:
                continue

            for event in self.detect_for_satellite(row["id"]):
                cur.execute("""
                    INSERT OR IGNORE INTO maneuver_events
                        (norad_id, sat_name, epoch_before, epoch_after, dt_hours,
                         delta_semi_major_km, delta_inclination_deg, delta_eccentricity,
                         velocity_residual_m_s, maneuver_type, confidence, estimated_dv_m_s,
                         detected_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    event["norad_id"], event["sat_name"], event["epoch_before"], event["epoch_after"],
                    event["dt_hours"], event["delta_semi_major_km"], event["delta_inclination_deg"],
                    event["delta_eccentricity"], event["velocity_residual_m_s"], event["maneuver_type"],
                    event["confidence"], event["estimated_dv_m_s"], now
                ))
                if cur.rowcount > 0:
                    new_count += 1

        conn.commit()
        conn.close()
        logger.info("Maneuver scan finished: %d objects, %d new events", len(norad_ids), new_count)
        return new_count

    def get_maneuver_events(
            self, limit: int, offset: int, sat_id: Optional[int] = None,
    ) -> Tuple[List[Dict[str, Any]], int]:
        """Return one page of detected maneuvers, newest first, optionally for one satellite.

        Raises:
            NotFoundError: If ``sat_id`` does not exist in the catalogue.
        """
        where, args = "", ()
        if sat_id is not None:
            sat = tle_service.get_satellite_by_id(sat_id)
            if sat is None:
                raise NotFoundError(f"Bu id ile uydu bulunamadı. ID: {sat_id}")
            where, args = "WHERE norad_id = ?", (sat["norad_id"],)

        conn = get_conn()
        try:
            total = conn.execute(f"SELECT COUNT(*) FROM maneuver_events {where}", args).fetchone()[0]
            rows = conn.execute(
                f"SELECT * FROM maneuver_events {where} ORDER BY epoch_after DESC LIMIT ? OFFSET ?",
                (*args, limit, offset),
            ).fetchall()
        finally:
            conn.close()
        return [dict(row) for row in rows], total


maneuver_detection_service = ManeuverDetectionService()
