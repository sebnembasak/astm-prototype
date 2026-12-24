"""Last fetch per Celestrak group."""

import sqlite3
from typing import Any, Dict, Optional


def get(conn: sqlite3.Connection, group: str) -> Optional[Dict[str, Any]]:
    row = conn.execute("SELECT * FROM tle_fetch_log WHERE group_name = ?", (group,)).fetchone()
    return dict(row) if row else None


def success_times(conn: sqlite3.Connection) -> Dict[str, Optional[str]]:
    """Time of the last successful fetch of every group that was ever requested."""
    return dict(conn.execute("SELECT group_name, last_success_at FROM tle_fetch_log").fetchall())


def record(
        conn: sqlite3.Connection, group: str, attempted_at: str, succeeded_at: Optional[str],
        status: str, record_count: int, error: Optional[str],
) -> None:
    """Store an attempt; the previous success time is kept when this one failed."""
    conn.execute(
        """
        INSERT INTO tle_fetch_log (group_name, last_attempt_at, last_success_at, last_status, record_count, error)
        VALUES (?, ?, ?, ?, ?, ?)
        ON CONFLICT(group_name) DO UPDATE SET
            last_attempt_at = excluded.last_attempt_at,
            last_success_at = COALESCE(excluded.last_success_at, tle_fetch_log.last_success_at),
            last_status = excluded.last_status,
            record_count = excluded.record_count,
            error = excluded.error
        """,
        (group, attempted_at, succeeded_at, status, record_count, error),
    )
