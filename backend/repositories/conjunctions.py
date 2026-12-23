"""Conjunction alerts and their archive."""

import sqlite3
from typing import Any, Dict, List, Sequence, Tuple

AlertRow = Tuple[int, int, str, float, float, float, str, str]


def replace_alerts(conn: sqlite3.Connection, alerts: Sequence[AlertRow], archived_at: str) -> None:
    """Archive the current alerts and store the new set."""
    conn.execute(
        """
        INSERT INTO conjunction_alerts_archive
            (sat1_norad_id, sat2_norad_id, tca, miss_distance_km, rel_velocity_km_s,
             score, event_type, created_at, archived_at)
        SELECT sat1_norad_id, sat2_norad_id, tca, miss_distance_km, rel_velocity_km_s,
               score, event_type, created_at, ?
        FROM conjunction_alerts
        """,
        (archived_at,),
    )
    conn.execute("DELETE FROM conjunction_alerts")
    conn.executemany(
        """
        INSERT INTO conjunction_alerts
            (sat1_norad_id, sat2_norad_id, tca, miss_distance_km, rel_velocity_km_s, score, event_type, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        alerts,
    )


def list_alerts(
        conn: sqlite3.Connection, event_types: Sequence[str], limit: int, offset: int,
) -> Tuple[List[Dict[str, Any]], int]:
    """One page of alerts of the given types, highest score first, and the total."""
    placeholders = ",".join("?" * len(event_types))
    total = conn.execute(
        f"SELECT COUNT(*) FROM conjunction_alerts WHERE event_type IN ({placeholders})", tuple(event_types),
    ).fetchone()[0]
    rows = conn.execute(
        f"""
        SELECT a.id, a.sat1_norad_id, a.sat2_norad_id, a.tca, a.miss_distance_km, a.rel_velocity_km_s,
               a.score, a.event_type, a.created_at,
               s1.sat_name AS sat1_name, s2.sat_name AS sat2_name
        FROM conjunction_alerts a
        JOIN raw_tles s1 ON a.sat1_norad_id = s1.norad_id
        JOIN raw_tles s2 ON a.sat2_norad_id = s2.norad_id
        WHERE a.event_type IN ({placeholders})
        ORDER BY a.score DESC, a.tca ASC
        LIMIT ? OFFSET ?
        """,
        (*event_types, limit, offset),
    )
    return [dict(row) for row in rows], total
