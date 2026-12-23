import sqlite3
from contextlib import closing

import pytest

from backend.config import get_settings
from backend.models import migrations
from backend.models.db import connection, get_conn, init_db
from backend.models.migrations import MIGRATIONS, SchemaVersionError, migrate
from backend.repositories import intelligence, maneuvers, satellites
from ingest.tle_fetcher import save_tles
from service.ssa_service import SSAService
from tests.tle_samples import GOES_16, ISS


def _version(conn):
    return conn.execute("PRAGMA user_version").fetchone()[0]


@pytest.fixture
def autocommit_conn(temp_db):
    with closing(sqlite3.connect(get_settings().db_path, isolation_level=None)) as conn:
        yield conn


def test_new_database_is_at_latest_version(temp_db):
    with connection() as conn:
        assert _version(conn) == len(MIGRATIONS)
        assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"


def test_reinitialising_keeps_schema_and_data(temp_db):
    save_tles([ISS])
    with connection() as conn:
        schema_cookie = conn.execute("PRAGMA schema_version").fetchone()[0]

    init_db()

    with connection() as conn:
        assert conn.execute("PRAGMA schema_version").fetchone()[0] == schema_cookie
        assert satellites.count(conn) == 1


def test_failed_migration_is_rolled_back(autocommit_conn, monkeypatch):
    def broken(conn):
        conn.execute("CREATE TABLE half_done (id INTEGER)")
        raise sqlite3.OperationalError("boom")
    monkeypatch.setattr(migrations, "MIGRATIONS", (*MIGRATIONS, broken))

    with pytest.raises(sqlite3.OperationalError, match="boom"):
        migrate(autocommit_conn)

    assert _version(autocommit_conn) == len(MIGRATIONS)
    assert not autocommit_conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'half_done'").fetchone()


def test_only_pending_migrations_run(autocommit_conn, monkeypatch):
    applied = []
    monkeypatch.setattr(migrations, "MIGRATIONS", (*MIGRATIONS, lambda _: applied.append("next")))

    migrate(autocommit_conn)
    migrate(autocommit_conn)

    assert applied == ["next"]


def test_database_from_newer_version_is_refused(autocommit_conn):
    autocommit_conn.execute(f"PRAGMA user_version = {len(MIGRATIONS) + 1}")

    with pytest.raises(SchemaVersionError):
        init_db()


def test_connection_rolls_back_on_error(temp_db):
    with pytest.raises(RuntimeError):
        with connection() as conn:
            satellites.upsert(conn, 1, "SAT", "1", "2", "epoch", "test", "now")
            raise RuntimeError

    with connection() as conn:
        assert satellites.count(conn) == 0


def test_foreign_keys_are_enforced(temp_db):
    with pytest.raises(sqlite3.IntegrityError):
        with connection() as conn:
            conn.execute("INSERT INTO satellite_intelligence (norad_id) VALUES (999)")


def test_reads_are_not_blocked_by_open_write(temp_db):
    save_tles([ISS])
    with closing(get_conn()) as writer:
        writer.execute("DELETE FROM raw_tles")
        with connection() as reader:
            assert satellites.count(reader) == 1
        writer.rollback()


def test_storing_no_events_reports_zero(temp_db):
    with connection() as conn:
        assert maneuvers.insert_new(conn, [], detected_at="now") == 0


def test_catalogue_can_be_refreshed_during_ssa_analysis(temp_db, monkeypatch):
    save_tles([ISS, GOES_16])
    get_settings().ucs_database_path.write_text("NORAD Number;Country of Operator/Owner\n25544;USA\n")
    service = SSAService()
    monkeypatch.setattr(service, "ensure_models_loaded", lambda: True)

    def classify_while_refreshing(*_):
        save_tles([ISS])
        return {
            "predicted_category": "Test", "confidence": 1.0, "cluster_id": 0,
            "is_anomaly": 0, "decay_risk": "DÜŞÜK", "predicted_at": "2026-07-01T00:00:00+00:00",
        }
    monkeypatch.setattr(service, "_classify", classify_while_refreshing)

    assert service.analyze_all_satellites() == 2
    assert service.analyze_all_satellites() == 2

    with connection() as conn:
        assert intelligence.count_unclassified(conn) == 0
        assert intelligence.list_page(conn, 10, 0)[1] == 2
