import sqlite3
from contextlib import closing

import pytest

from backend.config import get_settings
from backend.models.db import connection, init_db
from backend.models.migrations import MIGRATIONS
from backend.repositories import conjunctions, intelligence, satellites
from ingest.tle_fetcher import parse_epoch, save_tles
from tests.tle_samples import GOES_16, ISS

ISS_NORAD_ID, GOES_NORAD_ID = 25544, 41866
STATIONS_URL = "https://celestrak.org/NORAD/elements/gp.php?GROUP=stations&FORMAT=tle"


def _insert(conn, table, **values):
    columns = ", ".join(values)
    placeholders = ", ".join("?" * len(values))
    conn.execute(f"INSERT INTO {table} ({columns}) VALUES ({placeholders})", tuple(values.values()))


@pytest.fixture
def legacy_db():
    """Database as written before schema versioning, with row ids and naive timestamps."""
    path = get_settings().db_path
    with closing(sqlite3.connect(path)) as conn, conn:
        MIGRATIONS[0](conn)
        for row_id, norad_id, (name, line1, line2) in ((7, ISS_NORAD_ID, ISS), (8, GOES_NORAD_ID, GOES_16)):
            _insert(
                conn, "raw_tles", id=row_id, norad_id=norad_id, sat_name=name, line1=line1, line2=line2,
                epoch=parse_epoch(line1).removesuffix("+00:00"), source=STATIONS_URL,
                fetched_at="2026-07-01T12:00:00.5",
            )
        _insert(conn, "conjunction_alerts", sat1_id=7, sat2_id=8, tca="t", event_type="COLLISION", score=0.5)
        _insert(conn, "conjunction_alerts_archive", sat1_id=7, sat2_id=999, tca="t")
        for row_id, category in ((7, "Communications"), (999, "Orphan")):
            _insert(conn, "satellite_intelligence", sat_id=row_id, predicted_category=category)
        _insert(
            conn, "maneuver_events", norad_id=ISS_NORAD_ID, epoch_before="2026-06-01T00:00:00",
            epoch_after="2026-06-02T00:00:00", detected_at="2026-06-03T00:00:00+00:00",
        )
    return path


def test_references_are_translated_to_norad_ids(legacy_db):
    init_db()

    with connection() as conn:
        (alert,), total = conjunctions.list_alerts(conn, ["COLLISION"], 10, 0)
        assert total == 1
        assert (alert["sat1_norad_id"], alert["sat1_name"]) == (ISS_NORAD_ID, ISS[0])
        assert (alert["sat2_norad_id"], alert["sat2_name"]) == (GOES_NORAD_ID, GOES_16[0])
        assert intelligence.get(conn, ISS_NORAD_ID)["category"] == "Communications"
        assert intelligence.list_page(conn, 10, 0)[1] == 1
        archived = conn.execute("SELECT sat1_norad_id, sat2_norad_id FROM conjunction_alerts_archive").fetchone()
        assert tuple(archived) == (ISS_NORAD_ID, None)
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []


def test_naive_timestamps_and_source_urls_are_normalised(legacy_db):
    init_db()

    with connection() as conn:
        iss = satellites.get(conn, ISS_NORAD_ID)
        event = conn.execute("SELECT epoch_before, epoch_after, detected_at FROM maneuver_events").fetchone()
    assert iss["epoch"] == parse_epoch(ISS[1])
    assert iss["fetched_at"] == "2026-07-01T12:00:00.5+00:00"
    assert iss["source"] == "stations"
    assert tuple(event) == (
        "2026-06-01T00:00:00+00:00", "2026-06-02T00:00:00+00:00", "2026-06-03T00:00:00+00:00",
    )


def test_unchanged_tle_is_not_archived_after_migration(legacy_db):
    init_db()

    save_tles([ISS])

    with connection() as conn:
        assert satellites.list_history(conn, ISS_NORAD_ID) == []


def test_catalogue_without_norad_column_is_upgraded():
    with closing(sqlite3.connect(get_settings().db_path)) as conn, conn:
        conn.execute(
            "CREATE TABLE raw_tles (id INTEGER PRIMARY KEY, sat_name TEXT, line1 TEXT, line2 TEXT, "
            "epoch TEXT, source TEXT, fetched_at TEXT)"
        )
        for name in ("OLD NAME", ISS[0]):
            _insert(conn, "raw_tles", sat_name=name, line1=ISS[1], line2=ISS[2])

    init_db()

    with connection() as conn:
        assert [(s["norad_id"], s["sat_name"]) for s in satellites.list_all(conn)] == [(ISS_NORAD_ID, ISS[0])]


def test_previous_version_is_backed_up_once(legacy_db):
    init_db()
    backup = legacy_db.with_name("astm.v0.bak.db")
    with closing(sqlite3.connect(backup)) as conn:
        assert conn.execute("SELECT COUNT(*) FROM satellite_intelligence").fetchone()[0] == 2

    backup.unlink()
    init_db()

    assert not backup.exists()


def test_new_database_is_not_backed_up(temp_db):
    assert list(get_settings().data_dir.glob("*.bak*")) == []
