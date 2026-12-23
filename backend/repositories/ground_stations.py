"""User-registered ground stations."""

import sqlite3
from typing import Any, Dict, List, Optional


def list_all(conn: sqlite3.Connection) -> List[Dict[str, Any]]:
    return [dict(row) for row in conn.execute("SELECT * FROM ground_stations ORDER BY id")]


def find_by_name(conn: sqlite3.Connection, name: str) -> Optional[Dict[str, Any]]:
    """Case-insensitive lookup."""
    row = conn.execute("SELECT * FROM ground_stations WHERE LOWER(name) = LOWER(?)", (name,)).fetchone()
    return dict(row) if row else None


def insert(conn: sqlite3.Connection, station: Dict[str, Any], created_at: str) -> int:
    """Store a station and return its id."""
    return conn.execute(
        """
        INSERT INTO ground_stations (name, lat, lon, alt_km, min_elevation_deg, created_at)
        VALUES (:name, :lat, :lon, :alt_km, :min_elevation_deg, :created_at)
        """,
        {**station, "created_at": created_at},
    ).lastrowid
