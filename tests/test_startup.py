from datetime import timedelta

import pytest

from backend.jobs import JobRunner
from backend.models.db import connection
from backend.repositories import fetch_log
from backend.startup import queue_startup_jobs
from ingest.tle_fetcher import CELESTRAK_GROUPS
from processing.timeutil import utc_now

REFRESH_AND_SCREEN = ["tle-refresh", "conjunction-screening"]


@pytest.mark.parametrize(("catalogue_age_h", "missing_group", "screening_age_h", "expected"), [
    (100, None, 0, REFRESH_AND_SCREEN),
    (0, "active", 0, REFRESH_AND_SCREEN),
    (0, None, 3, ["conjunction-screening"]),
    (0, None, 0, []),
])
def test_only_outdated_data_is_renewed_at_startup(
        services, monkeypatch, catalogue_age_h, missing_group, screening_age_h, expected,
):
    def hours_ago(hours):
        return (utc_now() - timedelta(hours=hours)).isoformat()

    with connection() as conn:
        for group in CELESTRAK_GROUPS:
            succeeded_at = None if group == missing_group else hours_ago(catalogue_age_h)
            fetch_log.record(conn, group, hours_ago(0), succeeded_at, "fetched", 1, None)
    alerts = [{"created_at": hours_ago(screening_age_h)}]
    monkeypatch.setattr(services.conjunction, "get_alerts", lambda *_: (alerts, 1))
    submitted = []
    monkeypatch.setattr(JobRunner, "submit", lambda _self, kind, _operation: submitted.append(kind))

    queue_startup_jobs(services, JobRunner())

    assert submitted == expected
