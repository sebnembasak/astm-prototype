"""Celestrak ingestion with request throttling.

Run as a module to refresh the catalogue from the command line::

    python -m ingest.tle_fetcher
"""

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta
from email.utils import format_datetime
from enum import Enum
from typing import Dict, List, Mapping, Optional

import httpx

from backend import __version__
from backend.logging_config import configure_logging
from backend.models.db import connection, init_db
from backend.repositories import fetch_log, satellites
from ingest.gp_csv import TleRecord, decode_catalogue_number, parse_gp_csv, tle_epoch
from processing.timeutil import parse_utc, utc_now

logger = logging.getLogger(__name__)

USER_AGENT = f"ASTM-Prototype/{__version__} (+https://github.com/sebnembasak/astm-prototype)"
REQUEST_TIMEOUT_S = 20.0
MAX_ERROR_LENGTH = 200
# Celestrak publishes new GP data every two hours and blocks clients that poll faster.
MIN_FETCH_INTERVAL = timedelta(hours=2)
RETRY_AFTER_FAILURE = timedelta(minutes=15)
# Part of Celestrak's 403 answer when the client already downloaded the current data.
UP_TO_DATE_NOTICE = "has not updated since your last successful download"

CELESTRAK_GP_URL = "https://celestrak.org/NORAD/elements/gp.php?GROUP={group}&FORMAT=csv"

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


class GroupStatus(str, Enum):
    FETCHED = "fetched"
    NOT_MODIFIED = "not_modified"
    SKIPPED = "skipped"
    FAILED = "failed"
    # Celestrak answered but declined; asking again soon can get the address blocked.
    REFUSED = "refused"

    @property
    def is_failure(self) -> bool:
        return self in (GroupStatus.FAILED, GroupStatus.REFUSED)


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
        return bool(self.groups) and all(g.status.is_failure for g in self.groups)


class TleIngestError(RuntimeError):
    """Raised when every requested group failed to refresh."""

    def __init__(self, report: IngestReport):
        self.failures = "; ".join(f"{g.group}: {g.error}" for g in report.groups)
        super().__init__(f"No Celestrak group could be fetched ({self.failures})")
        self.report = report


def save_tles(records: List[TleRecord], source: str = "celestrak") -> int:
    """Upsert TLEs by NORAD id, archiving each TLE that is superseded by a newer epoch.

    Records older than the catalogued TLE are ignored, because Celestrak groups
    are refreshed independently and may lag behind each other.

    Returns:
        Number of records written.
    """
    written = 0
    now = utc_now().isoformat()
    with connection() as conn:
        for name, line1, line2 in records:
            norad_id = decode_catalogue_number(line1[2:7])
            new_epoch = tle_epoch(line1)
            existing = satellites.get(conn, norad_id)
            if existing and existing["epoch"]:
                current_epoch = parse_utc(existing["epoch"])
                if new_epoch < current_epoch:
                    continue
                if new_epoch > current_epoch:
                    satellites.archive(conn, existing, archived_at=now)
            satellites.upsert(conn, norad_id, name, line1, line2, new_epoch.isoformat(), source, fetched_at=now)
            written += 1
    return written


def _record_fetch(result: GroupResult, attempted_at: datetime) -> None:
    succeeded = result.status in (GroupStatus.FETCHED, GroupStatus.NOT_MODIFIED)
    timestamp = attempted_at.isoformat()
    with connection() as conn:
        fetch_log.record(
            conn, result.group, timestamp, timestamp if succeeded else None,
            result.status.value, result.stored, result.error,
        )


def _next_allowed_fetch(state: Optional[Dict[str, Optional[str]]]) -> Optional[datetime]:
    if not state or not state["last_attempt_at"]:
        return None
    failed = state["last_status"] == GroupStatus.FAILED.value
    interval = RETRY_AFTER_FAILURE if failed else MIN_FETCH_INTERVAL
    return parse_utc(state["last_attempt_at"]) + interval


def _refusal(response: httpx.Response) -> str:
    explanation = " ".join(response.text.split())[:MAX_ERROR_LENGTH]
    return f"HTTP {response.status_code}: {explanation}"


def fetch_group(group: str, url: str, client: httpx.Client, now: datetime) -> GroupResult:
    """Refresh one group unless it was fetched too recently."""
    with connection() as conn:
        state = fetch_log.get(conn, group)
    next_allowed = _next_allowed_fetch(state)
    if next_allowed and now < next_allowed:
        return GroupResult(group, GroupStatus.SKIPPED)

    headers = {}
    if state and state["last_success_at"]:
        last_success = parse_utc(state["last_success_at"])
        headers["If-Modified-Since"] = format_datetime(last_success, usegmt=True)

    try:
        response = client.get(url, headers=headers)
        is_up_to_date = response.status_code == httpx.codes.FORBIDDEN and UP_TO_DATE_NOTICE in response.text
        if response.status_code == httpx.codes.NOT_MODIFIED or (is_up_to_date and "If-Modified-Since" in headers):
            result = GroupResult(group, GroupStatus.NOT_MODIFIED)
        elif response.is_redirect or response.is_client_error:
            result = GroupResult(group, GroupStatus.REFUSED, error=_refusal(response))
            logger.warning("Celestrak refused group %s: %s", group, result.error)
        else:
            response.raise_for_status()
            records, rejected = parse_gp_csv(response.text)
            if not records:
                raise ValueError("response contained no valid records")
            stored = save_tles(records, source=group)
            result = GroupResult(group, GroupStatus.FETCHED, len(records) + rejected, stored, rejected)
    except (httpx.HTTPError, ValueError) as exc:
        logger.warning("Fetching group %s failed: %s", group, exc)
        result = GroupResult(group, GroupStatus.FAILED, error=str(exc))

    _record_fetch(result, now)
    return result


def _fetch_groups(groups: Mapping[str, str], client: httpx.Client, now: datetime) -> List[GroupResult]:
    """Refresh the groups in order, stopping at the first unexpected answer as Celestrak's usage policy asks."""
    results: List[GroupResult] = []
    stopped = False
    for name, url in groups.items():
        if stopped:
            results.append(GroupResult(name, GroupStatus.FAILED, error="not requested after the previous error"))
            continue
        result = fetch_group(name, url, client, now)
        results.append(result)
        stopped = result.status.is_failure and UP_TO_DATE_NOTICE not in result.error
    return results


def fetch_and_store(
    groups: Mapping[str, str] = CELESTRAK_GROUPS,
    client: Optional[httpx.Client] = None,
    now: Optional[datetime] = None,
) -> IngestReport:
    """Refresh every group that is due and report the outcome per group.

    Raises:
        TleIngestError: If no group could be refreshed.
    """
    now = now or utc_now()
    owns_client = client is None
    client = client or httpx.Client(headers={"User-Agent": USER_AGENT}, timeout=REQUEST_TIMEOUT_S)
    try:
        report = IngestReport(_fetch_groups(groups, client, now))
    finally:
        if owns_client:
            client.close()

    if report.all_failed:
        raise TleIngestError(report)
    return report


def main() -> None:
    configure_logging()
    init_db()
    report = fetch_and_store()
    for g in report.groups:
        logger.info("%-10s %-12s stored=%d rejected=%d", g.group, g.status.value, g.stored, g.rejected)
    logger.info("%d records stored.", report.total_stored)


if __name__ == "__main__":
    main()
