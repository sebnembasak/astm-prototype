"""Stored SSA assessments."""

import json
import sqlite3
from typing import Any, Dict, List, Optional, Sequence, Tuple

from backend.repositories.satellites import contains_pattern

_PURPOSE = "COALESCE(si.category, si.category_source)"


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


def list_page(
        conn: sqlite3.Connection, limit: int, offset: int, query: Optional[str] = None,
        regime: Optional[str] = None, purpose: Optional[str] = None, anomalies_only: bool = False,
) -> Tuple[List[Dict[str, Any]], int]:
    """One page of matching assessments ordered by satellite name, and the total.

    ``query`` matches part of the name or the NORAD id, ``purpose`` is one of the keys of ``count_purposes``.
    """
    conditions, params = ["1"], []
    if query:
        conditions.append("(s.sat_name LIKE ? ESCAPE '\\' OR CAST(s.norad_id AS TEXT) = ?)")
        params += [contains_pattern(query), query]
    if regime:
        conditions.append("si.regime = ?")
        params.append(regime)
    if purpose:
        conditions.append(f"{_PURPOSE} = ?")
        params.append(purpose)
    if anomalies_only:
        conditions.append("si.is_anomaly")

    source = f"""
        FROM satellite_intelligence si
        JOIN raw_tles s ON si.norad_id = s.norad_id
        WHERE {' AND '.join(conditions)}
    """
    total = conn.execute(f"SELECT COUNT(*) {source}", params).fetchone()[0]
    rows = conn.execute(
        f"SELECT s.sat_name, si.* {source} ORDER BY s.sat_name, s.norad_id LIMIT ? OFFSET ?",
        (*params, limit, offset),
    )
    return [dict(row) for row in rows], total


def count_purposes(conn: sqlite3.Connection) -> Dict[str, int]:
    """Number of assessed objects by purpose, or by object type for those without one; largest first."""
    return dict(conn.execute(
        f"SELECT {_PURPOSE}, COUNT(*) FROM satellite_intelligence si GROUP BY 1 ORDER BY 2 DESC"
    ).fetchall())


def count_anomalies(conn: sqlite3.Connection) -> int:
    return conn.execute("SELECT COUNT(*) FROM satellite_intelligence WHERE is_anomaly").fetchone()[0]


def get(conn: sqlite3.Connection, norad_id: int) -> Optional[Dict[str, Any]]:
    row = conn.execute(
        "SELECT * FROM satellite_intelligence WHERE norad_id = ?", (norad_id,),
    ).fetchone()
    return dict(row) if row else None


def count_unclassified(conn: sqlite3.Connection) -> int:
    return conn.execute(
        "SELECT COUNT(*) FROM raw_tles WHERE norad_id NOT IN (SELECT norad_id FROM satellite_intelligence)"
    ).fetchone()[0]


def save_model_report(conn: sqlite3.Connection, report: Dict[str, Any]) -> None:
    conn.execute("INSERT OR REPLACE INTO purpose_model_report (id, report) VALUES (1, ?)", (json.dumps(report),))


def get_model_report(conn: sqlite3.Connection) -> Optional[Dict[str, Any]]:
    row = conn.execute("SELECT report FROM purpose_model_report").fetchone()
    return json.loads(row["report"]) if row else None
