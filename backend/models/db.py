from pathlib import Path
import sqlite3

DB_PATH = Path(__file__).resolve().parents[2] / "data" / "astm.db"
DB_PATH.parent.mkdir(parents=True, exist_ok=True)


def get_conn():
    """Open a connection to the application database with ``sqlite3.Row`` rows."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    """Create missing tables and indexes; safe to run on every start."""
    conn = get_conn()
    curr = conn.cursor()

    curr.execute("""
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
    """)
    try:
        curr.execute("ALTER TABLE raw_tles ADD COLUMN norad_id INTEGER")
    except sqlite3.OperationalError:
        pass  # Column already exists.
    # Upserts need a full UNIQUE index; a partial one is not accepted by ON CONFLICT.
    curr.execute("DROP INDEX IF EXISTS idx_raw_tles_norad_id")
    curr.execute("""
        CREATE UNIQUE INDEX IF NOT EXISTS idx_raw_tles_norad_id
        ON raw_tles(norad_id)
    """)

    # Last fetch per Celestrak group, used to respect its polling limits.
    curr.execute("""
        CREATE TABLE IF NOT EXISTS tle_fetch_log (
            group_name TEXT PRIMARY KEY,
            last_attempt_at TEXT NOT NULL,
            last_success_at TEXT,
            last_status TEXT NOT NULL,
            record_count INTEGER NOT NULL DEFAULT 0,
            error TEXT
        )
    """)

    curr.execute("""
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
        """)

    curr.execute("""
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
    """)

    # Superseded TLEs, archived whenever a newer epoch arrives.
    curr.execute("""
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
    """)
    curr.execute("""
        CREATE INDEX IF NOT EXISTS idx_tle_history_norad_epoch
        ON tle_history(norad_id, epoch)
    """)

    curr.execute("""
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
    """)
    curr.execute("""
        CREATE UNIQUE INDEX IF NOT EXISTS idx_maneuver_events_unique
        ON maneuver_events(norad_id, epoch_before, epoch_after)
    """)

    curr.execute("""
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
    """)

    curr.execute("""
        CREATE TABLE IF NOT EXISTS ground_stations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            lat REAL NOT NULL,
            lon REAL NOT NULL,
            alt_km REAL DEFAULT 0.0,
            min_elevation_deg REAL DEFAULT 10.0,
            created_at TEXT
        )
    """)

    curr.execute("""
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
    """)
    curr.execute("""
        CREATE INDEX IF NOT EXISTS idx_pass_windows_station_aos
        ON pass_windows(station_id, aos)
    """)

    curr.execute("""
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
    """)
    curr.execute("""
        CREATE INDEX IF NOT EXISTS idx_scheduling_results_scenario
        ON scheduling_results(scenario_label)
    """)

    conn.commit()
    conn.close()


if __name__ == "__main__":
    init_db()
    print("Veritabanı tabloları başarıyla oluşturuldu/güncellendi.")
