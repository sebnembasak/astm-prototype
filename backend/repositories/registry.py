"""Stored payload registry."""

import sqlite3
from typing import Any, Dict, Iterable, List, Optional

from ingest.gcat import RegisteredPayload


def replace_all(conn: sqlite3.Connection, payloads: Iterable[RegisteredPayload], fetched_at: str) -> None:
    conn.execute("DELETE FROM payload_registry")
    conn.executemany(
        """
        INSERT INTO payload_registry
            (norad_id, name, purpose, country, inclination_deg, eccentricity, period_min, fetched_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        ((*payload, fetched_at) for payload in payloads),
    )


def list_all(conn: sqlite3.Connection) -> List[Dict[str, Any]]:
    return [dict(row) for row in conn.execute("SELECT * FROM payload_registry ORDER BY norad_id")]


def fetched_at(conn: sqlite3.Connection) -> Optional[str]:
    return conn.execute("SELECT MAX(fetched_at) FROM payload_registry").fetchone()[0]
