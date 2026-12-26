"""Conjunction alerts and their archive."""

import sqlite3
from typing import Any, Dict, List, Optional, Sequence, Tuple

from backend.repositories.satellites import contains_pattern

AlertRow = Tuple[int, int, str, float, float, Optional[float], str, str]

_ALERTS = """
    conjunction_alerts a
    JOIN raw_tles s1 ON a.sat1_norad_id = s1.norad_id
    JOIN raw_tles s2 ON a.sat2_norad_id = s2.norad_id
"""
_SELECT_ALERTS = f"SELECT a.*, s1.sat_name AS sat1_name, s2.sat_name AS sat2_name FROM {_ALERTS}"


def replace_alerts(conn: sqlite3.Connection, alerts: Sequence[AlertRow], archived_at: str) -> None:
    """Archive the current alerts and store the new set."""
    conn.execute(
        """
        INSERT INTO conjunction_alerts_archive
            (sat1_norad_id, sat2_norad_id, tca, miss_distance_km, rel_velocity_km_s,
             collision_probability, event_type, created_at, archived_at)
        SELECT sat1_norad_id, sat2_norad_id, tca, miss_distance_km, rel_velocity_km_s,
               collision_probability, event_type, created_at, ?
        FROM conjunction_alerts
        """,
        (archived_at,),
    )
    conn.execute("DELETE FROM conjunction_alerts")
    conn.executemany(
        """
        INSERT INTO conjunction_alerts
            (sat1_norad_id, sat2_norad_id, tca, miss_distance_km, rel_velocity_km_s,
             collision_probability, event_type, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        alerts,
    )


def list_alerts(
        conn: sqlite3.Connection, event_types: Sequence[str], limit: int, offset: int,
        min_probability: Optional[float] = None, query: Optional[str] = None,
) -> Tuple[List[Dict[str, Any]], int]:
    """One page of alerts of the given types, most likely collision first, and the total.

    ``query`` keeps the alerts where one object has it in its name or as its NORAD id.
    """
    condition = f"event_type IN ({','.join('?' * len(event_types))})"
    params: Tuple[Any, ...] = tuple(event_types)
    if min_probability is not None:
        condition += " AND collision_probability >= ?"
        params += (min_probability,)
    if query:
        condition += (
            " AND (s1.sat_name LIKE ? ESCAPE '\\' OR s2.sat_name LIKE ? ESCAPE '\\'"
            " OR ? IN (CAST(s1.norad_id AS TEXT), CAST(s2.norad_id AS TEXT)))"
        )
        params += (contains_pattern(query), contains_pattern(query), query)

    total = conn.execute(f"SELECT COUNT(*) FROM {_ALERTS} WHERE {condition}", params).fetchone()[0]
    rows = conn.execute(
        f"""
        {_SELECT_ALERTS}
        WHERE {condition}
        ORDER BY a.collision_probability DESC, a.miss_distance_km, a.id
        LIMIT ? OFFSET ?
        """,
        (*params, limit, offset),
    )
    return [dict(row) for row in rows], total


def get_alert(conn: sqlite3.Connection, alert_id: int) -> Optional[Dict[str, Any]]:
    row = conn.execute(f"{_SELECT_ALERTS} WHERE a.id = ?", (alert_id,)).fetchone()
    return dict(row) if row else None


def clear_archive(conn: sqlite3.Connection) -> None:
    conn.execute("DELETE FROM conjunction_alerts_archive")
