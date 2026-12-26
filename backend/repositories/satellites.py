"""Current TLE catalogue and its history."""

import json
import sqlite3
from typing import Any, Dict, List, Optional, Sequence, Tuple


def count(conn: sqlite3.Connection) -> int:
    return conn.execute("SELECT COUNT(*) FROM raw_tles").fetchone()[0]


def revision(conn: sqlite3.Connection) -> Tuple[int, Optional[str]]:
    """Value that changes whenever the catalogue is refreshed."""
    return tuple(conn.execute("SELECT COUNT(*), MAX(fetched_at) FROM raw_tles").fetchone())


def contains_pattern(text: str) -> str:
    """LIKE pattern (with ``\\`` as escape character) that matches values containing ``text``."""
    return "%" + text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def list_page(conn: sqlite3.Connection, limit: int, offset: int) -> List[Dict[str, Any]]:
    rows = conn.execute(
        "SELECT * FROM raw_tles ORDER BY sat_name, norad_id LIMIT ? OFFSET ?",
        (limit, offset),
    )
    return [dict(row) for row in rows]


def search(conn: sqlite3.Connection, query: str, limit: int, offset: int) -> Tuple[List[Dict[str, Any]], int]:
    """Entries whose name contains ``query`` or whose NORAD id equals it; returns one page and the total."""
    condition = "sat_name LIKE ? ESCAPE '\\' OR CAST(norad_id AS TEXT) = ?"
    params = (contains_pattern(query), query)
    total = conn.execute(f"SELECT COUNT(*) FROM raw_tles WHERE {condition}", params).fetchone()[0]
    rows = conn.execute(
        f"SELECT * FROM raw_tles WHERE {condition} ORDER BY sat_name, norad_id LIMIT ? OFFSET ?",
        (*params, limit, offset),
    )
    return [dict(row) for row in rows], total


def list_all(conn: sqlite3.Connection) -> List[Dict[str, Any]]:
    return [dict(row) for row in conn.execute("SELECT * FROM raw_tles ORDER BY norad_id")]


def get(conn: sqlite3.Connection, norad_id: int) -> Optional[Dict[str, Any]]:
    row = conn.execute("SELECT * FROM raw_tles WHERE norad_id = ?", (norad_id,)).fetchone()
    return dict(row) if row else None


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
    return list_histories(conn, [norad_id])[norad_id]


def list_histories(conn: sqlite3.Connection, norad_ids: Sequence[int]) -> Dict[int, List[Dict[str, Any]]]:
    """Archived TLEs of several objects by NORAD id, each in ascending epoch order."""
    histories: Dict[int, List[Dict[str, Any]]] = {norad_id: [] for norad_id in norad_ids}
    # A JSON list is one parameter; separate placeholders are limited in number.
    rows = conn.execute(
        """
        SELECT norad_id, sat_name, line1, line2, epoch, source, fetched_at, archived_at
        FROM tle_history
        WHERE norad_id IN (SELECT value FROM json_each(?))
        ORDER BY epoch
        """,
        (json.dumps(list(norad_ids)),),
    )
    for row in rows:
        histories[row["norad_id"]].append(dict(row))
    return histories


def delete_history(conn: sqlite3.Connection, archived_before: str) -> None:
    conn.execute("DELETE FROM tle_history WHERE archived_at < ?", (archived_before,))
