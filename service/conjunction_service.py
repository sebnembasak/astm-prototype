import logging
import math
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from sgp4.api import Satrec

from backend.models.db import get_conn
from processing.conjunction import Conjunction, compute_conjunction_for_pair
from processing.propagate_wrapper import propagate_satrec_single
from processing.propagator import tle_to_satrec
from processing.pruner import prune_pairs
from service.tle_service import tle_service

logger = logging.getLogger(__name__)

PRUNE_RADIUS_KM = 300.0
COLLISION_SAVE_THRESHOLD_KM = 150.0
COLLISION_MIN_SCORE = 0.05
ALWAYS_SAVED_EVENT_TYPES = frozenset({"DOCKING", "FORMATION", "GEO_NEIGHBOR"})

StateVector = Tuple[np.ndarray, np.ndarray]
AlertRow = Tuple[int, int, str, float, float, float, str, str]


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
        epoch = analysis_start_time or datetime.now(timezone.utc)
        satrecs, states, names = self._load_initial_states(epoch)
        if len(states) < 2:
            return {"status": "insufficient_data", "processed_pairs": 0, "alerts_saved": 0}

        positions = {sat_id: r for sat_id, (r, _) in states.items()}
        candidate_pairs = prune_pairs(positions, radius_km=PRUNE_RADIUS_KM)
        window_sec = duration_hours * 3600.0
        created_at = datetime.now(timezone.utc).isoformat()

        alerts: List[AlertRow] = []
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
            except (RuntimeError, ValueError):
                logger.warning("Conjunction assessment failed for pair %s-%s", id1, id2, exc_info=True)
                continue

            if conj is not None and self._should_save(conj):
                alerts.append((
                    id1, id2, conj.tca.isoformat(), conj.miss_distance_km,
                    conj.rel_velocity_km_s, conj.score, conj.event_type, created_at,
                ))

        self._replace_alerts(alerts)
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
                states[row["id"]] = propagate_satrec_single(satrec, epoch)
            except (RuntimeError, ValueError):
                skipped += 1
                continue
            satrecs[row["id"]] = satrec
            names[row["id"]] = row["sat_name"] or ""

        if skipped:
            logger.info("Skipped %d TLEs that could not be propagated to %s", skipped, epoch.isoformat())
        return satrecs, states, names

    @staticmethod
    def _should_save(conj: Conjunction) -> bool:
        if conj.event_type in ALWAYS_SAVED_EVENT_TYPES:
            return True
        return conj.score >= COLLISION_MIN_SCORE and conj.miss_distance_km < COLLISION_SAVE_THRESHOLD_KM

    @staticmethod
    def _replace_alerts(alerts: List[AlertRow]) -> None:
        archived_at = datetime.now(timezone.utc).isoformat()
        conn = get_conn()
        try:
            with conn:
                conn.execute("""
                    INSERT INTO conjunction_alerts_archive
                        (sat1_id, sat2_id, tca, miss_distance_km, rel_velocity_km_s,
                         score, event_type, created_at, archived_at)
                    SELECT sat1_id, sat2_id, tca, miss_distance_km, rel_velocity_km_s,
                           score, event_type, created_at, ?
                    FROM conjunction_alerts
                """, (archived_at,))
                conn.execute("DELETE FROM conjunction_alerts")
                conn.executemany("""
                    INSERT INTO conjunction_alerts
                        (sat1_id, sat2_id, tca, miss_distance_km, rel_velocity_km_s,
                         score, event_type, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """, alerts)
        finally:
            conn.close()

    def get_alerts(self, limit: int = 50, event_type: str = "COLLISION", page: int = 1) -> Dict[str, Any]:
        """Return a page of alerts filtered by a comma-separated list of event types."""
        event_types = [t.strip() for t in event_type.split(",") if t.strip()]
        placeholders = ",".join("?" * len(event_types))
        offset = (page - 1) * limit

        conn = get_conn()
        try:
            total = conn.execute(
                f"SELECT COUNT(*) FROM conjunction_alerts WHERE event_type IN ({placeholders})",
                event_types,
            ).fetchone()[0]
            rows = conn.execute(f"""
                SELECT a.id, a.sat1_id, a.sat2_id, a.tca, a.miss_distance_km, a.rel_velocity_km_s,
                       a.score, a.event_type, a.created_at,
                       s1.sat_name AS sat1_name, s2.sat_name AS sat2_name
                FROM conjunction_alerts a
                JOIN raw_tles s1 ON a.sat1_id = s1.id
                JOIN raw_tles s2 ON a.sat2_id = s2.id
                WHERE a.event_type IN ({placeholders})
                ORDER BY a.score DESC, a.tca ASC
                LIMIT ? OFFSET ?
            """, (*event_types, limit, offset)).fetchall()
        finally:
            conn.close()

        return {
            "items": [dict(row) for row in rows],
            "total": total,
            "page": page,
            "limit": limit,
            "pages": math.ceil(total / limit) if limit else 1,
        }


conjunction_service = ConjunctionService()
