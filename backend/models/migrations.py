"""Ordered schema migrations, tracked in SQLite's ``user_version``.

To change the schema, append a function to ``MIGRATIONS``; released migrations are never edited.
"""

import logging
import sqlite3
from typing import Callable, Tuple

logger = logging.getLogger(__name__)

_BASELINE_TABLES = (
    """
    CREATE TABLE IF NOT EXISTS raw_tles (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        norad_id INTEGER,
        sat_name TEXT,
        line1 TEXT,
        line2 TEXT,
        epoch TEXT,
        source TEXT,
        fetched_at TEXT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS tle_fetch_log (
        group_name TEXT PRIMARY KEY,
        last_attempt_at TEXT NOT NULL,
        last_success_at TEXT,
        last_status TEXT NOT NULL,
        record_count INTEGER NOT NULL DEFAULT 0,
        error TEXT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS conjunction_alerts (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        sat1_id INTEGER,
        sat2_id INTEGER,
        tca TEXT,
        miss_distance_km REAL,
        rel_velocity_km_s REAL,
        score REAL,
        event_type TEXT DEFAULT 'COLLISION',
        created_at TEXT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS conjunction_alerts_archive (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        sat1_id INTEGER,
        sat2_id INTEGER,
        tca TEXT,
        miss_distance_km REAL,
        rel_velocity_km_s REAL,
        score REAL,
        event_type TEXT DEFAULT 'COLLISION',
        created_at TEXT,
        archived_at TEXT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS tle_history (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        norad_id INTEGER,
        sat_name TEXT,
        line1 TEXT,
        line2 TEXT,
        epoch TEXT,
        source TEXT,
        fetched_at TEXT,
        archived_at TEXT
    )
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_tle_history_norad_epoch
    ON tle_history(norad_id, epoch)
    """,
    """
    CREATE TABLE IF NOT EXISTS maneuver_events (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        norad_id INTEGER,
        sat_name TEXT,
        epoch_before TEXT,
        epoch_after TEXT,
        dt_hours REAL,
        delta_semi_major_km REAL,
        delta_inclination_deg REAL,
        delta_eccentricity REAL,
        velocity_residual_m_s REAL,
        maneuver_type TEXT,
        confidence REAL,
        estimated_dv_m_s REAL,
        detected_at TEXT
    )
    """,
    """
    CREATE UNIQUE INDEX IF NOT EXISTS idx_maneuver_events_unique
    ON maneuver_events(norad_id, epoch_before, epoch_after)
    """,
    """
    CREATE TABLE IF NOT EXISTS satellite_intelligence (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        sat_id INTEGER UNIQUE,
        predicted_category TEXT,
        predicted_country TEXT,
        confidence REAL,
        cluster_id INTEGER,
        is_anomaly INTEGER,
        decay_risk TEXT,
        predicted_at TEXT,
        FOREIGN KEY (sat_id) REFERENCES raw_tles(id)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS ground_stations (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        lat REAL NOT NULL,
        lon REAL NOT NULL,
        alt_km REAL DEFAULT 0.0,
        min_elevation_deg REAL DEFAULT 10.0,
        created_at TEXT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS pass_windows (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        sat_id INTEGER,
        station_id INTEGER,
        aos TEXT,
        los TEXT,
        max_elevation_deg REAL,
        duration_s REAL,
        computed_at TEXT,
        FOREIGN KEY (sat_id) REFERENCES raw_tles(id),
        FOREIGN KEY (station_id) REFERENCES ground_stations(id)
    )
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_pass_windows_station_aos
    ON pass_windows(station_id, aos)
    """,
    """
    CREATE TABLE IF NOT EXISTS scheduling_results (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        scenario_label TEXT,
        sat_id INTEGER,
        station_name TEXT,
        aos TEXT,
        los TEXT,
        assigned INTEGER,
        created_at TEXT
    )
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_scheduling_results_scenario
    ON scheduling_results(scenario_label)
    """,
)

# Columns that were written without a UTC offset before versioning was introduced.
_NAIVE_TIMESTAMP_COLUMNS = {
    "raw_tles": ("epoch", "fetched_at"),
    "tle_history": ("epoch", "fetched_at", "archived_at"),
    "maneuver_events": ("epoch_before", "epoch_after"),
}


class SchemaVersionError(RuntimeError):
    """The database was created by a newer version of the application."""


def _baseline(conn: sqlite3.Connection) -> None:
    """Create the schema, or bring a database from before versioning up to it."""
    for statement in _BASELINE_TABLES:
        conn.execute(statement)

    if "norad_id" not in {row[1] for row in conn.execute("PRAGMA table_info(raw_tles)")}:
        conn.execute("ALTER TABLE raw_tles ADD COLUMN norad_id INTEGER")
    # Older databases may hold a partial index, which ON CONFLICT does not accept.
    conn.execute("DROP INDEX IF EXISTS idx_raw_tles_norad_id")
    conn.execute("CREATE UNIQUE INDEX idx_raw_tles_norad_id ON raw_tles(norad_id)")

    for table, columns in _NAIVE_TIMESTAMP_COLUMNS.items():
        for column in columns:
            conn.execute(
                f"UPDATE {table} SET {column} = {column} || '+00:00' "
                f"WHERE {column} LIKE '____-__-__T%' AND {column} NOT LIKE '%+__:__' AND {column} NOT LIKE '%Z'"
            )


_NORAD_KEYED_TABLES = (
    """
    CREATE TABLE new_raw_tles (
        norad_id INTEGER PRIMARY KEY,
        sat_name TEXT,
        line1 TEXT,
        line2 TEXT,
        epoch TEXT,
        source TEXT,
        fetched_at TEXT
    )
    """,
    """
    CREATE TABLE new_conjunction_alerts (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        sat1_norad_id INTEGER NOT NULL REFERENCES raw_tles(norad_id),
        sat2_norad_id INTEGER NOT NULL REFERENCES raw_tles(norad_id),
        tca TEXT,
        miss_distance_km REAL,
        rel_velocity_km_s REAL,
        score REAL,
        event_type TEXT DEFAULT 'COLLISION',
        created_at TEXT
    )
    """,
    """
    CREATE TABLE new_conjunction_alerts_archive (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        sat1_norad_id INTEGER,
        sat2_norad_id INTEGER,
        tca TEXT,
        miss_distance_km REAL,
        rel_velocity_km_s REAL,
        score REAL,
        event_type TEXT DEFAULT 'COLLISION',
        created_at TEXT,
        archived_at TEXT
    )
    """,
    """
    CREATE TABLE new_satellite_intelligence (
        norad_id INTEGER PRIMARY KEY REFERENCES raw_tles(norad_id),
        predicted_category TEXT,
        predicted_country TEXT,
        confidence REAL,
        cluster_id INTEGER,
        is_anomaly INTEGER,
        decay_risk TEXT,
        predicted_at TEXT
    )
    """,
)


def _key_satellites_by_norad_id(conn: sqlite3.Connection) -> None:
    """Replace the catalogue's surrogate row id with the NORAD id in every table.

    Archived alerts whose satellite is no longer catalogued keep a null id;
    current alerts and predictions without a satellite are dropped.
    """
    for statement in _NORAD_KEYED_TABLES:
        conn.execute(statement)

    conn.execute("""
        CREATE TEMP TABLE norad_by_row AS
        SELECT id, COALESCE(norad_id, CAST(substr(line1, 3, 5) AS INTEGER)) AS norad_id FROM raw_tles
    """)
    conn.execute("CREATE UNIQUE INDEX temp.idx_norad_by_row ON norad_by_row(id)")
    conn.execute("""
        INSERT OR REPLACE INTO new_raw_tles
        SELECT m.norad_id, t.sat_name, t.line1, t.line2, t.epoch, t.source, t.fetched_at
        FROM raw_tles t JOIN norad_by_row m ON m.id = t.id
        WHERE m.norad_id > 0
        ORDER BY t.id
    """)
    conn.execute("""
        INSERT INTO new_conjunction_alerts
        SELECT a.id, m1.norad_id, m2.norad_id, a.tca, a.miss_distance_km, a.rel_velocity_km_s,
               a.score, a.event_type, a.created_at
        FROM conjunction_alerts a
        JOIN norad_by_row m1 ON m1.id = a.sat1_id
        JOIN norad_by_row m2 ON m2.id = a.sat2_id
    """)
    conn.execute("""
        INSERT INTO new_conjunction_alerts_archive
        SELECT a.id, m1.norad_id, m2.norad_id, a.tca, a.miss_distance_km, a.rel_velocity_km_s,
               a.score, a.event_type, a.created_at, a.archived_at
        FROM conjunction_alerts_archive a
        LEFT JOIN norad_by_row m1 ON m1.id = a.sat1_id
        LEFT JOIN norad_by_row m2 ON m2.id = a.sat2_id
    """)
    conn.execute("""
        INSERT OR REPLACE INTO new_satellite_intelligence
        SELECT m.norad_id, si.predicted_category, si.predicted_country, si.confidence,
               si.cluster_id, si.is_anomaly, si.decay_risk, si.predicted_at
        FROM satellite_intelligence si JOIN norad_by_row m ON m.id = si.sat_id
        ORDER BY si.predicted_at
    """)
    conn.execute("DROP TABLE norad_by_row")

    # Never written by the application, and they reference the dropped row id.
    conn.execute("DROP TABLE pass_windows")
    conn.execute("DROP TABLE scheduling_results")
    for table in ("raw_tles", "conjunction_alerts", "conjunction_alerts_archive", "satellite_intelligence"):
        conn.execute(f"DROP TABLE {table}")
        conn.execute(f"ALTER TABLE new_{table} RENAME TO {table}")

    # Early versions stored the download URL instead of the group name.
    for table in ("raw_tles", "tle_history"):
        for group in ("stations", "visual"):
            conn.execute(
                f"UPDATE {table} SET source = ? WHERE source LIKE ?", (group, f"http%GROUP={group}&%"),
            )


def _add_collision_probability(conn: sqlite3.Connection) -> None:
    """Replace the distance score of current alerts; archived alerts keep theirs."""
    conn.execute("ALTER TABLE conjunction_alerts DROP COLUMN score")
    for table in ("conjunction_alerts", "conjunction_alerts_archive"):
        conn.execute(f"ALTER TABLE {table} ADD COLUMN collision_probability REAL")


def _drop_velocity_residual(conn: sqlite3.Connection) -> None:
    """Remove a column that always repeated the estimated delta-v."""
    conn.execute("ALTER TABLE maneuver_events DROP COLUMN velocity_residual_m_s")


def _rebuild_satellite_intelligence(conn: sqlite3.Connection) -> None:
    """Replace learned orbit clusters with regimes; the next analysis fills the table again."""
    conn.execute("DROP TABLE satellite_intelligence")
    conn.execute("""
        CREATE TABLE satellite_intelligence (
            norad_id INTEGER PRIMARY KEY REFERENCES raw_tles(norad_id),
            category TEXT,
            category_source TEXT NOT NULL,
            confidence REAL,
            country TEXT,
            regime TEXT NOT NULL,
            is_anomaly INTEGER NOT NULL,
            decay_risk TEXT NOT NULL,
            predicted_at TEXT NOT NULL
        )
    """)


def _add_payload_registry(conn: sqlite3.Connection) -> None:
    """Keep the registered purposes and the report of the model with the data they explain."""
    conn.execute("""
        CREATE TABLE payload_registry (
            norad_id INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            purpose TEXT NOT NULL,
            country TEXT,
            inclination_deg REAL,
            eccentricity REAL,
            period_min REAL,
            fetched_at TEXT NOT NULL
        )
    """)
    conn.execute("CREATE TABLE purpose_model_report (id INTEGER PRIMARY KEY CHECK (id = 1), report TEXT NOT NULL)")


MIGRATIONS: Tuple[Callable[[sqlite3.Connection], None], ...] = (
    _baseline,
    _key_satellites_by_norad_id,
    _add_collision_probability,
    _drop_velocity_residual,
    _rebuild_satellite_intelligence,
    _add_payload_registry,
)


def schema_version(conn: sqlite3.Connection) -> int:
    return conn.execute("PRAGMA user_version").fetchone()[0]


def migrate(conn: sqlite3.Connection) -> None:
    """Apply the pending migrations, each in its own transaction.

    Args:
        conn: Connection in autocommit mode (``isolation_level=None``).

    Raises:
        SchemaVersionError: If the database is newer than this code.
    """
    while (version := schema_version(conn)) < len(MIGRATIONS):
        with conn:
            conn.execute("BEGIN IMMEDIATE")
            if schema_version(conn) != version:
                continue  # Another process migrated while this one waited for the lock.
            MIGRATIONS[version](conn)
            conn.execute(f"PRAGMA user_version = {version + 1}")
        logger.info("Database schema migrated to version %d", version + 1)

    if version > len(MIGRATIONS):
        raise SchemaVersionError(
            f"Database schema version {version} is newer than the supported version {len(MIGRATIONS)}."
        )
