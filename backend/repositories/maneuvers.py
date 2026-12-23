"""Detected maneuver events."""

import sqlite3
from typing import Any, Dict, List, Optional, Sequence, Tuple


def replace_all(conn: sqlite3.Connection, events: Sequence[Dict[str, Any]], detected_at: str) -> int:
    """Store ``events`` as the complete list; known ones keep their detection time.

    Returns:
        Number of events whose epoch pair was not stored before.
    """
    known = {
        tuple(key): first_detected
        for *key, first_detected in conn.execute(
            "SELECT norad_id, epoch_before, epoch_after, detected_at FROM maneuver_events"
        )
    }
    rows = []
    for event in events:
        key = (event["norad_id"], event["epoch_before"], event["epoch_after"])
        rows.append({**event, "detected_at": known.get(key, detected_at), "is_new": key not in known})

    conn.execute("DELETE FROM maneuver_events")
    conn.executemany(
        """
        INSERT INTO maneuver_events
            (norad_id, sat_name, epoch_before, epoch_after, dt_hours,
             delta_semi_major_km, delta_inclination_deg, delta_eccentricity,
             maneuver_type, confidence, estimated_dv_m_s, detected_at)
        VALUES
            (:norad_id, :sat_name, :epoch_before, :epoch_after, :dt_hours,
             :delta_semi_major_km, :delta_inclination_deg, :delta_eccentricity,
             :maneuver_type, :confidence, :estimated_dv_m_s, :detected_at)
        """,
        rows,
    )
    return sum(row["is_new"] for row in rows)


def list_events(
        conn: sqlite3.Connection, limit: int, offset: int, norad_id: Optional[int] = None,
) -> Tuple[List[Dict[str, Any]], int]:
    """One page of events, newest first, optionally for one object, and the total."""
    where, args = ("", ()) if norad_id is None else ("WHERE norad_id = ?", (norad_id,))
    total = conn.execute(f"SELECT COUNT(*) FROM maneuver_events {where}", args).fetchone()[0]
    rows = conn.execute(
        f"SELECT * FROM maneuver_events {where} ORDER BY epoch_after DESC LIMIT ? OFFSET ?",
        (*args, limit, offset),
    )
    return [dict(row) for row in rows], total
