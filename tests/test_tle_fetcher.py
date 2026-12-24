from datetime import datetime, timedelta, timezone

import httpx
import pytest

from ingest.tle_fetcher import (
    MIN_FETCH_INTERVAL,
    GroupStatus,
    TleIngestError,
    fetch_and_store,
    save_tles,
)
from tests.tle_samples import GOES_16, ISS, as_csv, tle_checksum

T0 = datetime(2026, 7, 1, 12, 0, tzinfo=timezone.utc)
GROUPS = {"stations": "https://celestrak.test/stations", "geo": "https://celestrak.test/geo"}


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


def test_older_tle_does_not_replace_the_current_one(temp_db, services):
    newer = _with_epoch_day(ISS, "183.12120860")
    save_tles([newer], source="stations")

    assert save_tles([ISS, GOES_16], source="active") == 1

    row = _stored_rows(temp_db)[25544]
    assert (row["line1"], row["source"]) == (newer[1], "stations")
    assert services.tle.get_tle_history(25544) == [{**row, "archived_at": None}]


def test_same_epoch_updates_the_record_without_archiving(temp_db, services):
    save_tles([ISS], source="stations")

    assert save_tles([("ISS RENAMED", *ISS[1:])], source="active") == 1

    row = _stored_rows(temp_db)[25544]
    assert (row["sat_name"], row["source"]) == ("ISS RENAMED", "active")
    assert len(services.tle.get_tle_history(25544)) == 1


def test_successful_fetch_stores_records_and_reports_per_group(temp_db):
    celestrak = FakeCelestrak({
        GROUPS["stations"]: (200, as_csv(ISS)),
        GROUPS["geo"]: (200, as_csv(GOES_16)),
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
    celestrak = FakeCelestrak({GROUPS["stations"]: (200, as_csv(ISS))})
    groups = {"stations": GROUPS["stations"]}
    fetch_and_store(groups, client=celestrak.client(), now=T0)

    report = fetch_and_store(groups, client=celestrak.client(), now=T0 + MIN_FETCH_INTERVAL - timedelta(seconds=1))

    assert report.groups[0].status is GroupStatus.SKIPPED
    assert len(celestrak.requests) == 1


def test_conditional_request_after_interval_handles_not_modified(temp_db):
    groups = {"stations": GROUPS["stations"]}
    fetch_and_store(groups, client=FakeCelestrak({GROUPS["stations"]: (200, as_csv(ISS))}).client(), now=T0)
    celestrak = FakeCelestrak({GROUPS["stations"]: (304, "")})

    report = fetch_and_store(groups, client=celestrak.client(), now=T0 + MIN_FETCH_INTERVAL)

    assert report.groups[0].status is GroupStatus.NOT_MODIFIED
    assert celestrak.requests[0].headers["If-Modified-Since"] == "Wed, 01 Jul 2026 12:00:00 GMT"


def test_unexpected_answer_stops_the_remaining_requests(temp_db):
    celestrak = FakeCelestrak({
        GROUPS["stations"]: (200, as_csv(ISS)),
        GROUPS["geo"]: (503, "Service Unavailable"),
    })

    report = fetch_and_store({**GROUPS, "active": "https://celestrak.test/active"}, client=celestrak.client(), now=T0)

    assert [g.status for g in report.groups] == [GroupStatus.FETCHED, GroupStatus.FAILED, GroupStatus.FAILED]
    assert "503" in report.groups[1].error
    assert report.total_stored == 1
    assert len(celestrak.requests) == 2


def test_refused_group_waits_for_the_next_update_without_blocking_the_others(temp_db):
    notice = "GP data has not updated since your last successful download of GROUP=stations."
    celestrak = FakeCelestrak({GROUPS["stations"]: (403, notice), GROUPS["geo"]: (200, as_csv(GOES_16))})

    first = fetch_and_store(GROUPS, client=celestrak.client(), now=T0)
    second = fetch_and_store(GROUPS, client=celestrak.client(), now=T0 + MIN_FETCH_INTERVAL - timedelta(seconds=1))

    assert [g.status for g in first.groups] == [GroupStatus.REFUSED, GroupStatus.FETCHED]
    assert notice in first.groups[0].error
    assert [g.status for g in second.groups] == [GroupStatus.SKIPPED, GroupStatus.SKIPPED]


def test_all_groups_failing_raises(temp_db):
    celestrak = FakeCelestrak({GROUPS["stations"]: (403, "Forbidden")})

    with pytest.raises(TleIngestError) as excinfo:
        fetch_and_store(GROUPS, client=celestrak.client(), now=T0)

    assert all(g.status.is_failure for g in excinfo.value.report.groups)
    assert _stored_rows(temp_db) == {}
