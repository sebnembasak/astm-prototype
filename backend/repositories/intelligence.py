"""Stored SSA predictions."""

import sqlite3
from typing import Any, Dict, List, Optional, Sequence, Tuple


def upsert_many(conn: sqlite3.Connection, predictions: Sequence[Dict[str, Any]]) -> None:
    conn.executemany(
        """
        INSERT INTO satellite_intelligence
            (norad_id, predicted_category, confidence, cluster_id, is_anomaly,
             predicted_country, decay_risk, predicted_at)
        VALUES
            (:norad_id, :predicted_category, :confidence, :cluster_id, :is_anomaly,
             :predicted_country, :decay_risk, :predicted_at)
        ON CONFLICT(norad_id) DO UPDATE SET
            predicted_category = excluded.predicted_category,
            confidence = excluded.confidence,
            cluster_id = excluded.cluster_id,
            is_anomaly = excluded.is_anomaly,
            predicted_country = excluded.predicted_country,
            decay_risk = excluded.decay_risk,
            predicted_at = excluded.predicted_at
        """,
        predictions,
    )


def list_page(conn: sqlite3.Connection, limit: int, offset: int) -> Tuple[List[Dict[str, Any]], int]:
    """One page of predictions, newest first, and the total."""
    total = conn.execute(
        "SELECT COUNT(*) FROM satellite_intelligence si JOIN raw_tles s ON si.norad_id = s.norad_id"
    ).fetchone()[0]
    rows = conn.execute(
        """
        SELECT s.sat_name, si.predicted_category, si.confidence,
               si.cluster_id, si.is_anomaly, si.predicted_country, si.decay_risk
        FROM satellite_intelligence si
        JOIN raw_tles s ON si.norad_id = s.norad_id
        ORDER BY si.predicted_at DESC, si.norad_id
        LIMIT ? OFFSET ?
        """,
        (limit, offset),
    )
    return [dict(row) for row in rows], total


def get(conn: sqlite3.Connection, norad_id: int) -> Optional[Dict[str, Any]]:
    row = conn.execute(
        "SELECT predicted_category AS category, confidence, cluster_id FROM satellite_intelligence WHERE norad_id = ?",
        (norad_id,),
    ).fetchone()
    return dict(row) if row else None


def count_unclassified(conn: sqlite3.Connection) -> int:
    return conn.execute(
        "SELECT COUNT(*) FROM raw_tles WHERE norad_id NOT IN (SELECT norad_id FROM satellite_intelligence)"
    ).fetchone()[0]


def list_clusters(conn: sqlite3.Connection) -> List[Tuple[str, str, int]]:
    """TLE lines and orbit cluster of every classified object."""
    rows = conn.execute(
        "SELECT r.line1, r.line2, si.cluster_id"
        " FROM raw_tles r JOIN satellite_intelligence si ON si.norad_id = r.norad_id"
    )
    return [tuple(row) for row in rows]
