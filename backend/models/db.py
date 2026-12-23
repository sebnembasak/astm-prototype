import sqlite3
from contextlib import closing, contextmanager
from typing import Iterator

from backend.config import get_settings
from backend.models.migrations import migrate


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


def init_db() -> None:
    """Create or upgrade the database; safe to run on every start."""
    db_path = get_settings().db_path
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(db_path, isolation_level=None)) as conn:
        # Persistent setting: readers are not blocked while a writer is active.
        conn.execute("PRAGMA journal_mode = WAL")
        migrate(conn)


if __name__ == "__main__":
    init_db()
