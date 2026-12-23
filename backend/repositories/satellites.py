"""Current TLE catalogue and its history."""

import sqlite3
from typing import Any, Dict, List, Optional, Sequence, Tuple


def count(conn: sqlite3.Connection) -> int:
    return conn.execute("SELECT COUNT(*) FROM raw_tles").fetchone()[0]


def list_page(conn: sqlite3.Connection, limit: int, offset: int) -> List[Dict[str, Any]]:
    rows = conn.execute(
        "SELECT id, sat_name, epoch, source, fetched_at FROM raw_tles ORDER BY sat_name LIMIT ? OFFSET ?",
        (limit, offset),
    )
    return [dict(row) for row in rows]


def search(conn: sqlite3.Connection, query: str, limit: int, offset: int) -> Tuple[List[Dict[str, Any]], int]:
    """Case-insensitive substring search on names; returns one page and the total."""
    pattern = "%" + query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
    total = conn.execute(
        "SELECT COUNT(*) FROM raw_tles WHERE sat_name LIKE ? ESCAPE '\\'", (pattern,)
    ).fetchone()[0]
    rows = conn.execute(
        "SELECT id, sat_name, epoch, source FROM raw_tles WHERE sat_name LIKE ? ESCAPE '\\' "
        "ORDER BY sat_name LIMIT ? OFFSET ?",
        (pattern, limit, offset),
    )
    return [dict(row) for row in rows], total


def list_all(conn: sqlite3.Connection) -> List[Dict[str, Any]]:
    return [dict(row) for row in conn.execute("SELECT * FROM raw_tles ORDER BY id")]


def get(conn: sqlite3.Connection, sat_id: int) -> Optional[Dict[str, Any]]:
    row = conn.execute("SELECT * FROM raw_tles WHERE id = ?", (sat_id,)).fetchone()
    return dict(row) if row else None


def get_by_norad_id(conn: sqlite3.Connection, norad_id: int) -> Optional[Dict[str, Any]]:
    row = conn.execute("SELECT * FROM raw_tles WHERE norad_id = ?", (norad_id,)).fetchone()
    return dict(row) if row else None


def list_by_norad_ids(conn: sqlite3.Connection, norad_ids: Sequence[int]) -> List[Dict[str, Any]]:
    placeholders = ",".join("?" * len(norad_ids))
    rows = conn.execute(f"SELECT * FROM raw_tles WHERE norad_id IN ({placeholders})", tuple(norad_ids))
    return [dict(row) for row in rows]


def list_with_history(conn: sqlite3.Connection) -> List[Dict[str, Any]]:
    """Catalogue entries that have at least one archived TLE, ordered by NORAD id."""
    rows = conn.execute(
        "SELECT * FROM raw_tles WHERE norad_id IN (SELECT norad_id FROM tle_history) ORDER BY norad_id"
    )
    return [dict(row) for row in rows]


def upsert(
        conn: sqlite3.Connection, norad_id: int, name: str, line1: str, line2: str,
        epoch: str, source: str, fetched_at: str,
) -> None:
    conn.execute(
        """
        INSERT INTO raw_tles (norad_id, sat_name, line1, line2, epoch, source, fetched_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(norad_id) DO UPDATE SET
            sat_name = excluded.sat_name,
            line1 = excluded.line1,
            line2 = excluded.line2,
            epoch = excluded.epoch,
            source = excluded.source,
            fetched_at = excluded.fetched_at
        """,
        (norad_id, name, line1, line2, epoch, source, fetched_at),
    )


def archive(conn: sqlite3.Connection, satellite: Dict[str, Any], archived_at: str) -> None:
    """Copy a catalogue entry into the history before it is replaced."""
    conn.execute(
        """
        INSERT INTO tle_history (norad_id, sat_name, line1, line2, epoch, source, fetched_at, archived_at)
        VALUES (:norad_id, :sat_name, :line1, :line2, :epoch, :source, :fetched_at, :archived_at)
        """,
        {**satellite, "archived_at": archived_at},
    )


def list_history(conn: sqlite3.Connection, norad_id: int) -> List[Dict[str, Any]]:
    """Archived TLEs of one object in ascending epoch order."""
    rows = conn.execute(
        """
        SELECT norad_id, sat_name, line1, line2, epoch, source, fetched_at, archived_at
        FROM tle_history
        WHERE norad_id = ?
        ORDER BY epoch
        """,
        (norad_id,),
    )
    return [dict(row) for row in rows]
