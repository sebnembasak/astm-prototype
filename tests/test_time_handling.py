from datetime import datetime, timedelta, timezone

import pytest

from processing.propagator import utc_dt_to_jd
from processing.timeutil import as_utc, parse_utc

NOON_UTC = datetime(2026, 7, 1, 12, 0, tzinfo=timezone.utc)
NOON_IN_ISTANBUL = datetime(2026, 7, 1, 15, 0, tzinfo=timezone(timedelta(hours=3)))


@pytest.mark.parametrize("value", [NOON_UTC, NOON_IN_ISTANBUL, NOON_UTC.replace(tzinfo=None)])
def test_same_instant_has_one_representation(value):
    assert as_utc(value).isoformat() == "2026-07-01T12:00:00+00:00"
    assert parse_utc(value.isoformat()) == NOON_UTC
    assert utc_dt_to_jd(value) == utc_dt_to_jd(NOON_UTC)
