"""Stored SSA assessments."""

import sqlite3
from typing import Any, Dict, List, Optional, Sequence, Tuple


def upsert_many(conn: sqlite3.Connection, assessments: Sequence[Dict[str, Any]]) -> None:
    conn.executemany(
        """
        INSERT OR REPLACE INTO satellite_intelligence
            (norad_id, category, category_source, confidence, country, regime, is_anomaly, decay_risk, predicted_at)
        VALUES
            (:norad_id, :category, :category_source, :confidence, :country, :regime, :is_anomaly,
             :decay_risk, :predicted_at)
        """,
        assessments,
    )


def list_page(conn: sqlite3.Connection, limit: int, offset: int) -> Tuple[List[Dict[str, Any]], int]:
    """One page of assessments, newest first, and the total."""
    total = conn.execute(
        "SELECT COUNT(*) FROM satellite_intelligence si JOIN raw_tles s ON si.norad_id = s.norad_id"
    ).fetchone()[0]
    rows = conn.execute(
        """
        SELECT s.sat_name, si.*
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
        "SELECT * FROM satellite_intelligence WHERE norad_id = ?", (norad_id,),
    ).fetchone()
    return dict(row) if row else None


def count_unclassified(conn: sqlite3.Connection) -> int:
    return conn.execute(
        "SELECT COUNT(*) FROM raw_tles WHERE norad_id NOT IN (SELECT norad_id FROM satellite_intelligence)"
    ).fetchone()[0]
