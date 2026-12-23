import logging
from typing import Any, Dict, List, Optional, Tuple

from backend.models.db import connection
from backend.repositories import maneuvers, satellites
from processing.maneuver_detection import detect_maneuver
from processing.timeutil import utc_now
from service.errors import NotFoundError
from service.tle_service import tle_service

logger = logging.getLogger(__name__)


class ManeuverDetectionService:
    """Maneuver detection over archived TLE histories."""

    def detect_for_satellite(self, norad_id: int) -> List[Dict[str, Any]]:
        """Return maneuvers detected between consecutive TLE epochs of one satellite."""
        history = tle_service.get_tle_history(norad_id)
        return self._detect_events(history)

    @staticmethod
    def _detect_events(history: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        events = []
        for tle_before, tle_after in zip(history, history[1:]):
            detection = detect_maneuver(tle_before, tle_after)
            if detection is not None and detection.is_maneuver:
                events.append({
                    **vars(detection),
                    "norad_id": tle_after["norad_id"],
                    "sat_name": history[-1]["sat_name"],
                })
        return events

    def detect_all_satellites(self) -> int:
        """Scan every satellite with TLE history and store new maneuver events.

        Already stored epoch pairs are skipped by the table's unique index.

        Returns:
            Number of newly inserted events.
        """
        with connection() as conn:
            histories = [
                [*satellites.list_history(conn, sat["norad_id"]), sat]
                for sat in satellites.list_with_history(conn)
            ]

        events = [event for history in histories for event in self._detect_events(history)]
        with connection() as conn:
            new_count = maneuvers.insert_new(conn, events, detected_at=utc_now().isoformat())

        logger.info("Maneuver scan finished: %d objects, %d new events", len(histories), new_count)
        return new_count

    def get_maneuver_events(
            self, limit: int, offset: int, norad_id: Optional[int] = None,
    ) -> Tuple[List[Dict[str, Any]], int]:
        """Return one page of detected maneuvers, newest first, optionally for one satellite.

        Raises:
            NotFoundError: If ``norad_id`` does not exist in the catalogue.
        """
        with connection() as conn:
            if norad_id is not None and satellites.get(conn, norad_id) is None:
                raise NotFoundError(f"Uydu bulunamadı. NORAD ID: {norad_id}")
            return maneuvers.list_events(conn, limit, offset, norad_id)


maneuver_detection_service = ManeuverDetectionService()
