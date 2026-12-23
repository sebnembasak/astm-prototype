import logging
from datetime import datetime
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
from sgp4.api import Satrec

from backend.models.db import connection
from backend.repositories import conjunctions
from processing.conjunction import Conjunction, compute_conjunction_for_pair
from processing.propagate_wrapper import propagate_satrec_single
from processing.propagator import tle_to_satrec
from processing.pruner import prune_pairs
from processing.timeutil import utc_now
from service.tle_service import tle_service

logger = logging.getLogger(__name__)

PRUNE_RADIUS_KM = 300.0
COLLISION_SAVE_THRESHOLD_KM = 150.0
COLLISION_MIN_SCORE = 0.05
ALWAYS_SAVED_EVENT_TYPES = frozenset({"DOCKING", "FORMATION", "GEO_NEIGHBOR"})

StateVector = Tuple[np.ndarray, np.ndarray]


class ConjunctionService:
    """Catalogue-wide conjunction screening and alert retrieval."""

    def run_conjunction_screening(
            self,
            analysis_start_time: Optional[datetime] = None,
            duration_hours: float = 2.0,
    ) -> Dict[str, Any]:
        """Screen the full TLE catalogue for close approaches.

        Candidate pairs are selected with a KD-tree over positions at the
        screening epoch and refined with SGP4. Previous alerts are archived and
        replaced by the new set in a single transaction.

        Args:
            analysis_start_time: Screening epoch in UTC. Defaults to now.
            duration_hours: Look-ahead window of the analytic TCA filter.

        Returns:
            Summary with ``status``, ``processed_pairs`` and ``alerts_saved``.
        """
        epoch = analysis_start_time or utc_now()
        satrecs, states, names = self._load_initial_states(epoch)
        if len(states) < 2:
            return {"status": "insufficient_data", "processed_pairs": 0, "alerts_saved": 0}

        positions = {norad_id: r for norad_id, (r, _) in states.items()}
        candidate_pairs = prune_pairs(positions, radius_km=PRUNE_RADIUS_KM)
        window_sec = duration_hours * 3600.0
        created_at = utc_now().isoformat()

        alerts: List[conjunctions.AlertRow] = []
        for id1, id2 in candidate_pairs:
            (r1, v1), (r2, v2) = states[id1], states[id2]
            try:
                conj = compute_conjunction_for_pair(
                    satrecs[id1], satrecs[id2], epoch, r1, v1, r2, v2,
                    propagate_satrec_single,
                    analytic_window_sec=window_sec,
                    sat1_name=names[id1],
                    sat2_name=names[id2],
                )
            except RuntimeError:
                logger.warning("Conjunction assessment failed for pair %s-%s", id1, id2, exc_info=True)
                continue

            if self._should_save(conj):
                alerts.append((
                    id1, id2, conj.tca.isoformat(), conj.miss_distance_km,
                    conj.rel_velocity_km_s, conj.score, conj.event_type, created_at,
                ))

        with connection() as conn:
            conjunctions.replace_alerts(conn, alerts, archived_at=utc_now().isoformat())
        logger.info(
            "Conjunction screening finished: %d objects, %d candidate pairs, %d alerts",
            len(states), len(candidate_pairs), len(alerts),
        )
        return {"status": "completed", "processed_pairs": len(candidate_pairs), "alerts_saved": len(alerts)}

    @staticmethod
    def _load_initial_states(
            epoch: datetime,
    ) -> Tuple[Dict[int, Satrec], Dict[int, StateVector], Dict[int, str]]:
        """Build SGP4 records and epoch state vectors, skipping unusable TLEs."""
        satrecs: Dict[int, Satrec] = {}
        states: Dict[int, StateVector] = {}
        names: Dict[int, str] = {}
        skipped = 0

        for row in tle_service.get_all_tles():
            try:
                satrec = tle_to_satrec(row["line1"], row["line2"])
                states[row["norad_id"]] = propagate_satrec_single(satrec, epoch)
            except (RuntimeError, ValueError):
                skipped += 1
                continue
            satrecs[row["norad_id"]] = satrec
            names[row["norad_id"]] = row["sat_name"] or ""

        if skipped:
            logger.info("Skipped %d TLEs that could not be propagated to %s", skipped, epoch.isoformat())
        return satrecs, states, names

    @staticmethod
    def _should_save(conj: Conjunction) -> bool:
        if conj.event_type in ALWAYS_SAVED_EVENT_TYPES:
            return True
        return conj.score >= COLLISION_MIN_SCORE and conj.miss_distance_km < COLLISION_SAVE_THRESHOLD_KM

    def get_alerts(
            self, event_types: Sequence[str], limit: int, offset: int,
    ) -> Tuple[List[Dict[str, Any]], int]:
        """Return one page of alerts of the given event types, highest score first."""
        with connection() as conn:
            return conjunctions.list_alerts(conn, event_types, limit, offset)


conjunction_service = ConjunctionService()
