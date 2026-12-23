import logging
from typing import Any, Dict, List, Optional, Tuple

from backend.models.db import connection
from backend.repositories import maneuvers, satellites
from processing.maneuver_detection import detect_maneuvers
from processing.timeutil import utc_now
from service.errors import NotFoundError

logger = logging.getLogger(__name__)


class ManeuverDetectionService:
    """Maneuver detection over archived TLE histories."""

    def detect_all_satellites(self) -> int:
        """Scan every satellite with TLE history and rebuild the stored events.

        Returns:
            Number of events that were not known before.
        """
        with connection() as conn:
            histories = [
                [*satellites.list_history(conn, sat["norad_id"]), sat]
                for sat in satellites.list_with_history(conn)
            ]

        events = [
            {**vars(detection), "norad_id": history[-1]["norad_id"], "sat_name": history[-1]["sat_name"]}
            for history in histories
            for detection in detect_maneuvers(history)
        ]
        with connection() as conn:
            new_count = maneuvers.replace_all(conn, events, detected_at=utc_now().isoformat())

        logger.info(
            "Maneuver scan finished: %d objects, %d events, %d new", len(histories), len(events), new_count,
        )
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
