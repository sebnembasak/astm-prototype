"""Detected maneuver events."""

import sqlite3
from typing import Any, Dict, List, Optional, Sequence, Tuple


def insert_new(conn: sqlite3.Connection, events: Sequence[Dict[str, Any]], detected_at: str) -> int:
    """Store the events whose epoch pair is not known yet; returns how many were new."""
    return conn.executemany(
        """
        INSERT OR IGNORE INTO maneuver_events
            (norad_id, sat_name, epoch_before, epoch_after, dt_hours,
             delta_semi_major_km, delta_inclination_deg, delta_eccentricity,
             velocity_residual_m_s, maneuver_type, confidence, estimated_dv_m_s, detected_at)
        VALUES
            (:norad_id, :sat_name, :epoch_before, :epoch_after, :dt_hours,
             :delta_semi_major_km, :delta_inclination_deg, :delta_eccentricity,
             :velocity_residual_m_s, :maneuver_type, :confidence, :estimated_dv_m_s, :detected_at)
        """,
        [{**event, "detected_at": detected_at} for event in events],
    ).rowcount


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
