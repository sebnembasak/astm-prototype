import logging
from typing import Any, Dict, List, Optional, Tuple

from backend.models.db import connection
from backend.repositories import maneuvers, satellites
from processing.maneuver_detection import detect_maneuvers, mean_altitude_km, predicted_altitudes
from processing.object_type import object_type
from processing.timeutil import utc_now
from service.errors import ManeuverEventNotFoundError, SatelliteNotFoundError

logger = logging.getLogger(__name__)

PASSIVE_TYPES = ("DEBRIS", "ROCKET_BODY")


class ManeuverDetectionService:
    """Maneuver detection over archived TLE histories."""

    def detect_all_satellites(self) -> int:
        """Scan every satellite with TLE history and rebuild the stored events.

        Debris and rocket bodies cannot maneuver, so a change of theirs is an error of the TLEs.

        Returns:
            Number of events that were not known before.
        """
        with connection() as conn:
            current = [
                sat for sat in satellites.list_with_history(conn)
                if object_type(sat["sat_name"]) not in PASSIVE_TYPES
            ]
            archived = satellites.list_histories(conn, [sat["norad_id"] for sat in current])
        histories = [[*archived[sat["norad_id"]], sat] for sat in current]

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
            SatelliteNotFoundError: If ``norad_id`` does not exist in the catalogue.
        """
        with connection() as conn:
            if norad_id is not None and satellites.get(conn, norad_id) is None:
                raise SatelliteNotFoundError(norad_id)
            return maneuvers.list_events(conn, limit, offset, norad_id)

    def get_altitude_history(self, event_id: int) -> Dict[str, Any]:
        """Return the measured altitudes of the object and the ones expected without the maneuver.

        Raises:
            ManeuverEventNotFoundError: If the event does not exist or its TLEs are no longer archived.
        """
        with connection() as conn:
            event = maneuvers.get(conn, event_id)
            if event is None:
                raise ManeuverEventNotFoundError(event_id)
            history = satellites.list_history(conn, event["norad_id"])
            current = satellites.get(conn, event["norad_id"])
        by_epoch = {tle["epoch"]: tle for tle in [*history, *([current] if current else [])]}
        try:
            before, after = by_epoch[event["epoch_before"]], by_epoch[event["epoch_after"]]
        except KeyError as exc:
            raise ManeuverEventNotFoundError(event_id) from exc
        return {
            "measured": [
                {"time": epoch, "altitude_km": mean_altitude_km(tle)} for epoch, tle in sorted(by_epoch.items())
            ],
            "predicted": [
                {"time": time.isoformat(), "altitude_km": altitude}
                for time, altitude in predicted_altitudes(before, after)
            ],
        }
