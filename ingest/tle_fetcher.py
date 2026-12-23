"""Celestrak TLE ingestion with request throttling and record validation.

Run as a module to refresh the catalogue from the command line::

    python -m ingest.tle_fetcher
"""

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from enum import Enum
from typing import Dict, List, Mapping, Optional, Tuple

import httpx

from backend import __version__
from backend.models.db import get_conn, init_db

logger = logging.getLogger(__name__)

USER_AGENT = f"ASTM-Prototype/{__version__} (+https://github.com/sebnembasak/astm-prototype)"
REQUEST_TIMEOUT_S = 20.0
# Celestrak publishes new GP data every two hours and blocks clients that poll faster.
MIN_FETCH_INTERVAL = timedelta(hours=2)
RETRY_AFTER_FAILURE = timedelta(minutes=15)
TLE_LINE_LENGTH = 69

CELESTRAK_GP_URL = "https://celestrak.org/NORAD/elements/gp.php?GROUP={group}&FORMAT=tle"

CELESTRAK_GROUPS = {
    group: CELESTRAK_GP_URL.format(group=group)
    for group in (
        "stations",
        "active",
        # Mostly sun-synchronous Earth-observation satellites; the pool for ground-scheduling scenarios.
        "resource",
        # Celestrak has no catch-all debris group; these are the fragmentation events it tracks.
        "fengyun-1c-debris",
        "cosmos-2251-debris",
        "iridium-33-debris",
        "cosmos-1408-debris",
    )
}

TleRecord = Tuple[str, str, str]


class GroupStatus(str, Enum):
    FETCHED = "fetched"
    NOT_MODIFIED = "not_modified"
    SKIPPED = "skipped"
    FAILED = "failed"


@dataclass
class GroupResult:
    """Outcome of refreshing one Celestrak group."""

    group: str
    status: GroupStatus
    received: int = 0
    stored: int = 0
    rejected: int = 0
    error: Optional[str] = None


@dataclass
class IngestReport:
    """Per-group outcome of a catalogue refresh."""

    groups: List[GroupResult]

    @property
    def total_stored(self) -> int:
        return sum(g.stored for g in self.groups)

    @property
    def all_failed(self) -> bool:
        return bool(self.groups) and all(g.status is GroupStatus.FAILED for g in self.groups)


class TleIngestError(RuntimeError):
    """Raised when every requested group failed to refresh."""

    def __init__(self, report: IngestReport):
        errors = "; ".join(f"{g.group}: {g.error}" for g in report.groups)
        super().__init__(f"No Celestrak group could be fetched ({errors})")
        self.report = report


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def tle_checksum_valid(line: str) -> bool:
    """Check the modulo-10 checksum in column 69 of a TLE line."""
    if len(line) != TLE_LINE_LENGTH or not line[-1].isdigit():
        return False
    total = sum(int(c) if c.isdigit() else 1 if c == "-" else 0 for c in line[:-1])
    return total % 10 == int(line[-1])


def parse_epoch(line1: str) -> Optional[str]:
    """ISO-8601 UTC epoch of a TLE line 1, or ``None`` if it cannot be parsed."""
    try:
        yy = int(line1[18:20])
        day_of_year = float(line1[20:32])
    except ValueError:
        return None
    year = 2000 + yy if yy < 57 else 1900 + yy
    return (datetime(year, 1, 1) + timedelta(days=day_of_year - 1)).isoformat()


def validate_tle(line1: str, line2: str) -> Optional[str]:
    """Return why a TLE pair is invalid, or ``None`` if it is well formed."""
    if not (line1.startswith("1 ") and line2.startswith("2 ")):
        return "unexpected line numbers"
    if len(line1) != TLE_LINE_LENGTH or len(line2) != TLE_LINE_LENGTH:
        return "unexpected line length"
    if not (tle_checksum_valid(line1) and tle_checksum_valid(line2)):
        return "checksum mismatch"
    if line1[2:7] != line2[2:7] or not line1[2:7].strip().isdigit():
        return "catalogue number mismatch"
    if parse_epoch(line1) is None:
        return "unparseable epoch"
    return None


def parse_tle_text(text: str) -> Tuple[List[TleRecord], int]:
    """Extract valid three-line TLE records from Celestrak text.

    Malformed records are skipped and the parser resynchronises on the next
    name/line-1/line-2 triplet, so one broken entry does not shift the rest.

    Returns:
        The valid ``(name, line1, line2)`` records and the number of rejected ones.
    """
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    records: List[TleRecord] = []
    rejected = 0
    i = 0
    while i + 2 < len(lines):
        name, line1, line2 = lines[i], lines[i + 1], lines[i + 2]
        if line1.startswith("1 ") and line2.startswith("2 "):
            reason = validate_tle(line1, line2)
            if reason is None:
                records.append((name, line1, line2))
            else:
                rejected += 1
                logger.debug("Rejected TLE for %s: %s", name, reason)
            i += 3
        else:
            if lines[i].startswith(("1 ", "2 ")):
                rejected += 1
            i += 1
    return records, rejected


def save_tles(records: List[TleRecord], source: str = "celestrak") -> int:
    """Upsert TLEs by NORAD id, archiving the previous TLE when its epoch changes.

    Returns:
        Number of records written.
    """
    now = _utcnow().isoformat()
    conn = get_conn()
    try:
        with conn:
            for name, line1, line2 in records:
                norad_id = int(line1[2:7])
                epoch = parse_epoch(line1)
                existing = conn.execute(
                    "SELECT sat_name, line1, line2, epoch, source, fetched_at FROM raw_tles WHERE norad_id = ?",
                    (norad_id,),
                ).fetchone()
                if existing and existing["epoch"] != epoch:
                    conn.execute(
                        """
                        INSERT INTO tle_history (norad_id, sat_name, line1, line2, epoch, source, fetched_at, archived_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (norad_id, existing["sat_name"], existing["line1"], existing["line2"],
                         existing["epoch"], existing["source"], existing["fetched_at"], now),
                    )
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
                    (norad_id, name, line1, line2, epoch, source, now),
                )
    finally:
        conn.close()
    return len(records)


def _load_fetch_state(group: str) -> Optional[Dict[str, Optional[str]]]:
    conn = get_conn()
    try:
        row = conn.execute(
            "SELECT last_attempt_at, last_success_at, last_status FROM tle_fetch_log WHERE group_name = ?",
            (group,),
        ).fetchone()
    finally:
        conn.close()
    return dict(row) if row else None


def _record_fetch(result: GroupResult, attempted_at: datetime) -> None:
    succeeded = result.status in (GroupStatus.FETCHED, GroupStatus.NOT_MODIFIED)
    conn = get_conn()
    try:
        with conn:
            conn.execute(
                """
                INSERT INTO tle_fetch_log (group_name, last_attempt_at, last_success_at, last_status, record_count, error)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(group_name) DO UPDATE SET
                    last_attempt_at = excluded.last_attempt_at,
                    last_success_at = COALESCE(excluded.last_success_at, tle_fetch_log.last_success_at),
                    last_status = excluded.last_status,
                    record_count = excluded.record_count,
                    error = excluded.error
                """,
                (result.group, attempted_at.isoformat(), attempted_at.isoformat() if succeeded else None,
                 result.status.value, result.stored, result.error),
            )
    finally:
        conn.close()


def _next_allowed_fetch(state: Optional[Dict[str, Optional[str]]]) -> Optional[datetime]:
    if not state or not state["last_attempt_at"]:
        return None
    failed = state["last_status"] == GroupStatus.FAILED.value
    interval = RETRY_AFTER_FAILURE if failed else MIN_FETCH_INTERVAL
    return datetime.fromisoformat(state["last_attempt_at"]) + interval


def fetch_group(group: str, url: str, client: httpx.Client, now: datetime) -> GroupResult:
    """Refresh one group unless it was fetched too recently."""
    state = _load_fetch_state(group)
    next_allowed = _next_allowed_fetch(state)
    if next_allowed and now < next_allowed:
        return GroupResult(group, GroupStatus.SKIPPED)

    headers = {}
    if state and state["last_success_at"]:
        last_success = datetime.fromisoformat(state["last_success_at"])
        headers["If-Modified-Since"] = format_datetime(last_success, usegmt=True)

    try:
        response = client.get(url, headers=headers)
        if response.status_code == httpx.codes.NOT_MODIFIED:
            result = GroupResult(group, GroupStatus.NOT_MODIFIED)
        else:
            response.raise_for_status()
            records, rejected = parse_tle_text(response.text)
            if not records:
                raise ValueError("response contained no valid TLE records")
            stored = save_tles(records, source=group)
            result = GroupResult(group, GroupStatus.FETCHED, len(records) + rejected, stored, rejected)
    except (httpx.HTTPError, ValueError) as exc:
        logger.warning("Fetching TLE group %s failed: %s", group, exc)
        result = GroupResult(group, GroupStatus.FAILED, error=str(exc))

    _record_fetch(result, now)
    return result


def fetch_and_store(
    groups: Mapping[str, str] = CELESTRAK_GROUPS,
    client: Optional[httpx.Client] = None,
    now: Optional[datetime] = None,
) -> IngestReport:
    """Refresh every group that is due and report the outcome per group.

    Raises:
        TleIngestError: If no group could be refreshed.
    """
    now = now or _utcnow()
    owns_client = client is None
    client = client or httpx.Client(headers={"User-Agent": USER_AGENT}, timeout=REQUEST_TIMEOUT_S)
    try:
        report = IngestReport([fetch_group(name, url, client, now) for name, url in groups.items()])
    finally:
        if owns_client:
            client.close()

    if report.all_failed:
        raise TleIngestError(report)
    return report


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    init_db()
    report = fetch_and_store()
    for g in report.groups:
        logger.info("%-10s %-12s stored=%d rejected=%d", g.group, g.status.value, g.stored, g.rejected)
    logger.info("%d TLE records stored.", report.total_stored)


if __name__ == "__main__":
    main()
