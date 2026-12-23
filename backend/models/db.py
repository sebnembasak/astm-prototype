import logging
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path
from typing import Iterator

from backend.config import get_settings
from backend.models.migrations import MIGRATIONS, migrate, schema_version

logger = logging.getLogger(__name__)


def get_conn() -> sqlite3.Connection:
    """Open a connection with ``sqlite3.Row`` rows and foreign keys enforced; the caller closes it."""
    conn = sqlite3.connect(get_settings().db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


@contextmanager
def connection() -> Iterator[sqlite3.Connection]:
    """Connection scoped to one unit of work: committed on success, rolled back on error."""
    with closing(get_conn()) as conn, conn:
        yield conn


def is_database_ready() -> bool:
    """Whether the catalogue can be queried."""
    try:
        with connection() as conn:
            conn.execute("SELECT 1 FROM raw_tles LIMIT 1").fetchone()
    except sqlite3.Error:
        logger.exception("Database health check failed")
        return False
    return True


def _back_up_before_migration(conn: sqlite3.Connection, db_path: Path) -> None:
    version = schema_version(conn)
    has_tables = conn.execute("SELECT EXISTS (SELECT 1 FROM sqlite_master)").fetchone()[0]
    if not has_tables or version >= len(MIGRATIONS):
        return
    backup_path = db_path.with_name(f"{db_path.stem}.v{version}.bak{db_path.suffix}")
    with closing(sqlite3.connect(backup_path)) as backup:
        conn.backup(backup)
    logger.info("Database backed up to %s before migration", backup_path)


def init_db() -> None:
    """Create or upgrade the database, keeping a backup of the previous schema version.

    Safe to run on every start.
    """
    db_path = get_settings().db_path
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(db_path, isolation_level=None)) as conn:
        # Persistent setting: readers are not blocked while a writer is active.
        conn.execute("PRAGMA journal_mode = WAL")
        _back_up_before_migration(conn, db_path)
        migrate(conn)


if __name__ == "__main__":
    init_db()
