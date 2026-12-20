from datetime import datetime, timedelta, timezone

import httpx
import pytest

from ingest.tle_fetcher import (
    MIN_FETCH_INTERVAL,
    RETRY_AFTER_FAILURE,
    GroupStatus,
    TleIngestError,
    fetch_and_store,
    parse_tle_text,
    save_tles,
    tle_checksum_valid,
    validate_tle,
)
from tests.tle_samples import GOES_16, ISS, tle_checksum, with_norad_id

T0 = datetime(2026, 7, 1, 12, 0, tzinfo=timezone.utc)
GROUPS = {"stations": "https://celestrak.test/stations", "geo": "https://celestrak.test/geo"}


def _text(*records):
    return "\n".join("\n".join(record) for record in records) + "\n"


def _with_epoch_day(tle, day: str):
    name, line1, line2 = tle
    line1 = f"{line1[:20]}{day}{line1[32:68]}"
    return name, line1 + tle_checksum(line1), line2


class FakeCelestrak:
    """Serves canned responses per URL and records the requests it receives."""

    def __init__(self, responses):
        self.responses = responses
        self.requests = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        status, body = self.responses[str(request.url)]
        return httpx.Response(status, text=body)

    def client(self) -> httpx.Client:
        return httpx.Client(transport=httpx.MockTransport(self.handler))


def _stored_rows(db):
    conn = db.get_conn()
    try:
        return {row["norad_id"]: dict(row) for row in conn.execute("SELECT * FROM raw_tles")}
    finally:
        conn.close()


def test_checksum_detects_corruption():
    _, line1, _ = ISS
    corrupted = line1[:20] + ("7" if line1[20] != "7" else "8") + line1[21:]

    assert tle_checksum_valid(line1)
    assert not tle_checksum_valid(corrupted)
    assert not tle_checksum_valid(line1[:-1])


def test_validate_rejects_mismatched_catalogue_numbers():
    _, line1, _ = ISS
    _, _, other_line2 = GOES_16

    assert validate_tle(ISS[1], ISS[2]) is None
    assert validate_tle(line1, other_line2) == "catalogue number mismatch"


def test_parser_skips_invalid_records_and_resynchronises():
    name, line1, line2 = ISS
    bad_checksum = (name, line1, line2[:-1] + str((int(line2[-1]) + 1) % 10))
    text = "\n".join([
        "CELESTRAK BANNER",
        *GOES_16,
        *bad_checksum,
        "TRUNCATED SAT", line1,
        *with_norad_id(ISS, 99001, "ISS CLONE"),
    ])

    records, rejected = parse_tle_text(text)

    assert [r[0] for r in records] == ["GOES 16", "ISS CLONE"]
    assert rejected == 2


def test_save_updates_source_and_archives_superseded_epoch(temp_db):
    save_tles([ISS], source="stations")
    save_tles([_with_epoch_day(ISS, "183.12120860")], source="active")

    row = _stored_rows(temp_db)[25544]
    conn = temp_db.get_conn()
    history = conn.execute("SELECT epoch, source FROM tle_history WHERE norad_id = 25544").fetchall()
    conn.close()

    assert row["source"] == "active"
    assert row["epoch"].startswith("2026-07-02")
    assert len(history) == 1
    assert history[0]["source"] == "stations"
    assert history[0]["epoch"].startswith("2026-07-01")


def test_successful_fetch_stores_records_and_reports_per_group(temp_db):
    celestrak = FakeCelestrak({
        GROUPS["stations"]: (200, _text(ISS)),
        GROUPS["geo"]: (200, _text(GOES_16)),
    })

    report = fetch_and_store(GROUPS, client=celestrak.client(), now=T0)

    assert [(g.group, g.status, g.stored) for g in report.groups] == [
        ("stations", GroupStatus.FETCHED, 1),
        ("geo", GroupStatus.FETCHED, 1),
    ]
    assert report.total_stored == 2
    assert set(_stored_rows(temp_db)) == {25544, 41866}
    assert "If-Modified-Since" not in celestrak.requests[0].headers


def test_groups_are_not_requested_again_within_minimum_interval(temp_db):
    celestrak = FakeCelestrak({GROUPS["stations"]: (200, _text(ISS))})
    groups = {"stations": GROUPS["stations"]}
    fetch_and_store(groups, client=celestrak.client(), now=T0)

    report = fetch_and_store(groups, client=celestrak.client(), now=T0 + MIN_FETCH_INTERVAL - timedelta(seconds=1))

    assert report.groups[0].status is GroupStatus.SKIPPED
    assert len(celestrak.requests) == 1


def test_conditional_request_after_interval_handles_not_modified(temp_db):
    groups = {"stations": GROUPS["stations"]}
    fetch_and_store(groups, client=FakeCelestrak({GROUPS["stations"]: (200, _text(ISS))}).client(), now=T0)
    celestrak = FakeCelestrak({GROUPS["stations"]: (304, "")})

    report = fetch_and_store(groups, client=celestrak.client(), now=T0 + MIN_FETCH_INTERVAL)

    assert report.groups[0].status is GroupStatus.NOT_MODIFIED
    assert celestrak.requests[0].headers["If-Modified-Since"] == "Wed, 01 Jul 2026 12:00:00 GMT"


def test_partial_failure_is_reported_without_raising(temp_db):
    celestrak = FakeCelestrak({
        GROUPS["stations"]: (200, _text(ISS)),
        GROUPS["geo"]: (503, "Service Unavailable"),
    })

    report = fetch_and_store(GROUPS, client=celestrak.client(), now=T0)

    failed = report.groups[1]
    assert failed.status is GroupStatus.FAILED
    assert "503" in failed.error
    assert report.total_stored == 1


@pytest.mark.parametrize("status, body", [(403, "Forbidden"), (200, "No GP data found")])
def test_all_groups_failing_raises(temp_db, status, body):
    celestrak = FakeCelestrak({url: (status, body) for url in GROUPS.values()})

    with pytest.raises(TleIngestError) as excinfo:
        fetch_and_store(GROUPS, client=celestrak.client(), now=T0)

    assert all(g.status is GroupStatus.FAILED for g in excinfo.value.report.groups)
    assert _stored_rows(temp_db) == {}


def test_failed_group_is_retried_after_short_backoff(temp_db):
    groups = {"stations": GROUPS["stations"]}
    with pytest.raises(TleIngestError):
        fetch_and_store(groups, client=FakeCelestrak({GROUPS["stations"]: (500, "")}).client(), now=T0)
    celestrak = FakeCelestrak({GROUPS["stations"]: (200, _text(ISS))})

    early = fetch_and_store(groups, client=celestrak.client(), now=T0 + RETRY_AFTER_FAILURE / 2)
    retried = fetch_and_store(groups, client=celestrak.client(), now=T0 + RETRY_AFTER_FAILURE)

    assert early.groups[0].status is GroupStatus.SKIPPED
    assert retried.groups[0].status is GroupStatus.FETCHED
    assert "If-Modified-Since" not in celestrak.requests[0].headers
