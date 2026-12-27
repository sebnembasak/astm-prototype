"""Ready-made database, so that a new installation opens with data instead of an empty globe.

A scheduled GitHub workflow builds it and attaches it to a release::

    python -m backend.snapshot astm.db.gz
"""

import gzip
import logging
import shutil
import sqlite3
import sys
import tempfile
from contextlib import closing
from datetime import timedelta
from pathlib import Path
from typing import Optional

import httpx

from backend.config import Settings, get_settings
from backend.logging_config import configure_logging
from backend.models.db import connection, get_conn, init_db
from backend.models.migrations import MIGRATIONS, schema_version
from backend.repositories import conjunctions, satellites
from backend.services import build_services
from processing.timeutil import utc_now

logger = logging.getLogger(__name__)

DOWNLOAD_TIMEOUT_S = 20.0
# Long enough to compare several TLEs per object, short enough to keep the download small.
HISTORY_KEPT = timedelta(days=3)


class SnapshotError(RuntimeError):
    """Raised when a snapshot cannot be used or is not worth publishing."""


def _check(path: Path) -> None:
    with closing(sqlite3.connect(path)) as conn:
        if schema_version(conn) > len(MIGRATIONS):
            raise SnapshotError("it was made by a newer version of the application")
        if conn.execute("PRAGMA quick_check").fetchone()[0] != "ok" or not satellites.count(conn):
            raise SnapshotError("it is damaged or empty")


def restore_snapshot(settings: Settings, client: Optional[httpx.Client] = None) -> bool:
    """Download the published snapshot if there is no database yet.

    Failing is not an error: the application then downloads everything itself.

    Returns:
        Whether a snapshot was installed.
    """
    if settings.db_path.exists() or not settings.snapshot_url:
        return False
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    try:
        # In the data directory, because only a move within one file system is atomic.
        with (
            tempfile.TemporaryDirectory(dir=settings.data_dir) as directory,
            client or httpx.Client(timeout=DOWNLOAD_TIMEOUT_S) as http,
        ):
            packed, unpacked = Path(directory, "snapshot.gz"), Path(directory, "snapshot.db")
            with http.stream("GET", settings.snapshot_url, follow_redirects=True) as response:
                response.raise_for_status()
                with packed.open("wb") as file:
                    # Raw bytes: the file stays compressed even if the server labels it as gzip.
                    for chunk in response.iter_raw():
                        file.write(chunk)
            with gzip.open(packed) as source, unpacked.open("wb") as target:
                shutil.copyfileobj(source, target)
            _check(unpacked)
            unpacked.replace(settings.db_path)
    except (httpx.HTTPError, OSError, EOFError, sqlite3.Error, SnapshotError) as e:
        logger.warning("Starting without the ready-made database: %s", e)
        return False
    logger.info("Installed the ready-made database")
    return True


def export_snapshot(path: Path) -> None:
    """Write a compact, compressed copy of the database to ``path``."""
    with tempfile.TemporaryDirectory() as directory:
        copy = Path(directory, "snapshot.db")
        with closing(get_conn()) as conn:
            conn.execute("VACUUM INTO ?", (str(copy),))
        with copy.open("rb") as source, gzip.open(path, "wb") as target:
            shutil.copyfileobj(source, target)


def build_snapshot(path: Path) -> None:
    """Bring the previous snapshot up to date and write the result to ``path``.

    Raises:
        SnapshotError: If a Celestrak group could not be fetched; the previous snapshot stays in use.
        TleIngestError: If no group could be fetched.
        RegistryUnavailableError: If the purposes were never downloaded and cannot be now.
    """
    settings = get_settings()
    restore_snapshot(settings)
    init_db()
    services = build_services(settings)

    failed = [f"{g.group}: {g.error}" for g in services.tle.update_tles_from_source().groups if g.status.is_failure]
    if failed:
        raise SnapshotError(f"Not every group could be fetched ({', '.join(failed)})")
    with connection() as conn:
        satellites.delete_history(conn, archived_before=(utc_now() - HISTORY_KEPT).isoformat())
    services.maneuver_detection.detect_all_satellites()
    services.conjunction.run_conjunction_screening()
    services.ssa.train_model()
    services.ssa.analyze_all_satellites()
    with connection() as conn:
        conjunctions.clear_archive(conn)
    export_snapshot(path)


if __name__ == "__main__":
    configure_logging()
    build_snapshot(Path(sys.argv[1]))
