import logging
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
from sgp4.api import Satrec

from backend.models.db import connection
from backend.repositories import conjunctions, satellites
from processing.cdm import CdmObject, format_cdm, message_id
from processing.conjunction import MONITORING_THRESHOLD_KM, Conjunction, assess_pair
from processing.propagator import propagate, tle_to_satrec
from processing.pruner import find_candidates
from processing.timeutil import parse_utc, utc_now
from service.errors import EmptyCatalogueError, NotFoundError, OutdatedAlertError
from service.tle_service import TleService

logger = logging.getLogger(__name__)

# SGP4 errors grow by kilometres per day in LEO, past the distances screened for.
MAX_TLE_AGE = timedelta(days=3)
# The stored TCA has microsecond precision, which is centimetres of relative motion.
CDM_MISS_TOLERANCE_KM = 0.001
ALWAYS_SAVED_EVENT_TYPES = frozenset({"DOCKING", "FORMATION", "GEO_NEIGHBOR"})


class ConjunctionService:
    """Catalogue-wide conjunction screening and alert retrieval."""

    def __init__(self, tle: TleService):
        self._tle = tle

    def run_conjunction_screening(
            self,
            analysis_start_time: Optional[datetime] = None,
            duration_hours: float = 2.0,
    ) -> Dict[str, Any]:
        """Screen every object with a recent TLE for close approaches over the look-ahead window.

        Each pair is reported once, at its closest approach. Previous alerts are
        archived and replaced by the new set in a single transaction.

        Args:
            analysis_start_time: Screening epoch in UTC. Defaults to now.
            duration_hours: Look-ahead window.

        Returns:
            Summary with ``screened_objects``, ``stale_objects``,
            ``processed_pairs`` and ``alerts_saved``.

        Raises:
            EmptyCatalogueError: If fewer than two objects have a recent TLE.
        """
        epoch = analysis_start_time or utc_now()
        window_s = duration_hours * 3600.0
        objects, stale = self._load_objects(epoch)
        if len(objects) < 2:
            raise EmptyCatalogueError(
                f"Taranacak güncel TLE yok; {stale} kayıt {MAX_TLE_AGE.days} günden eski."
                " Önce TLE verilerini güncelleyin."
            )

        candidates = find_candidates([satrec for _, satrec in objects], epoch, window_s)
        created_at = utc_now().isoformat()

        alerts: List[conjunctions.AlertRow] = []
        for first, second, estimate_s in candidates:
            (row1, satrec1), (row2, satrec2) = objects[first], objects[second]
            try:
                conj = assess_pair(
                    satrec1, satrec2, epoch, estimate_s, window_s, propagate,
                    sat1_name=row1["sat_name"] or "", sat2_name=row2["sat_name"] or "",
                )
            except RuntimeError:
                logger.warning(
                    "Conjunction assessment failed for pair %s-%s", row1["norad_id"], row2["norad_id"], exc_info=True,
                )
                continue

            if self._should_save(conj):
                alerts.append((
                    row1["norad_id"], row2["norad_id"], conj.tca.isoformat(), conj.miss_distance_km,
                    conj.rel_velocity_km_s, conj.collision_probability, conj.event_type, created_at,
                ))

        with connection() as conn:
            conjunctions.replace_alerts(conn, alerts, archived_at=utc_now().isoformat())
        logger.info(
            "Conjunction screening finished: %d objects, %d stale TLEs skipped, %d candidate pairs, %d alerts",
            len(objects), stale, len(candidates), len(alerts),
        )
        return {
            "screened_objects": len(objects),
            "stale_objects": stale,
            "processed_pairs": len(candidates),
            "alerts_saved": len(alerts),
        }

    def _load_objects(self, epoch: datetime) -> Tuple[List[Tuple[Dict[str, Any], Satrec]], int]:
        """Catalogue rows with their SGP4 records, and the number of rows whose TLE is too old."""
        objects, stale, invalid = [], 0, 0
        for row in self._tle.get_all_tles():
            try:
                satrec = tle_to_satrec(row["line1"], row["line2"])
                tle_age = abs(epoch - parse_utc(row["epoch"]))
            except (TypeError, ValueError):
                invalid += 1
                continue
            if tle_age > MAX_TLE_AGE:
                stale += 1
            else:
                objects.append((row, satrec))

        if invalid:
            logger.warning("Skipped %d catalogue entries with an invalid TLE", invalid)
        return objects, stale

    @staticmethod
    def _should_save(conj: Conjunction) -> bool:
        return conj.event_type in ALWAYS_SAVED_EVENT_TYPES or conj.miss_distance_km < MONITORING_THRESHOLD_KM

    def get_alerts(
            self, event_types: Sequence[str], limit: int, offset: int, min_probability: Optional[float] = None,
    ) -> Tuple[List[Dict[str, Any]], int]:
        """Return one page of alerts of the given event types, most likely collision first."""
        with connection() as conn:
            return conjunctions.list_alerts(conn, event_types, limit, offset, min_probability)

    def export_cdm(self, alert_id: int) -> Tuple[str, str]:
        """Write a stored alert as a CCSDS Conjunction Data Message.

        Returns:
            Message id and message text.

        Raises:
            NotFoundError: If the alert does not exist.
            OutdatedAlertError: If the current TLEs no longer reproduce the alert.
        """
        with connection() as conn:
            alert = conjunctions.get_alert(conn, alert_id)
            if alert is None:
                raise NotFoundError("Uyarı bulunamadı; liste yeni bir taramayla değişmiş olabilir.")
            rows = [satellites.get(conn, alert[key]) for key in ("sat1_norad_id", "sat2_norad_id")]

        tca, created_at = parse_utc(alert["tca"]), parse_utc(alert["created_at"])
        object1, object2 = (self._cdm_object(row, tca) for row in rows)
        miss_km = float(np.linalg.norm(object2.r_km - object1.r_km))
        if abs(miss_km - alert["miss_distance_km"]) > CDM_MISS_TOLERANCE_KM:
            raise OutdatedAlertError("TLE verileri bu taramadan sonra güncellendi; yeni tarama başlatın.")

        return (
            message_id(object1.norad_id, object2.norad_id, created_at),
            format_cdm(object1, object2, tca, created_at, alert["collision_probability"]),
        )

    @staticmethod
    def _cdm_object(row: Dict[str, Any], tca: datetime) -> CdmObject:
        satrec = tle_to_satrec(row["line1"], row["line2"])
        r_km, v_km_s = propagate(satrec, tca)
        return CdmObject(
            norad_id=row["norad_id"], name=row["sat_name"], international_designator=satrec.intldesg,
            tle_epoch=parse_utc(row["epoch"]), r_km=r_km, v_km_s=v_km_s,
        )
