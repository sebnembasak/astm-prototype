from datetime import datetime, timedelta, timezone

import pytest

from ingest.tle_fetcher import parse_epoch
from processing.maneuver_detection import detect_maneuver
from processing.propagator import utc_dt_to_jd
from processing.timeutil import as_utc, parse_utc
from service.maneuver_service import maneuver_service
from tests.tle_samples import ISS

NOON_UTC = datetime(2026, 7, 1, 12, 0, tzinfo=timezone.utc)
NOON_IN_ISTANBUL = datetime(2026, 7, 1, 15, 0, tzinfo=timezone(timedelta(hours=3)))
NAME, LINE1, LINE2 = ISS


@pytest.mark.parametrize("value", [NOON_UTC, NOON_IN_ISTANBUL, NOON_UTC.replace(tzinfo=None)])
def test_same_instant_has_one_representation(value):
    assert as_utc(value).isoformat() == "2026-07-01T12:00:00+00:00"
    assert parse_utc(value.isoformat()) == NOON_UTC
    assert utc_dt_to_jd(value) == utc_dt_to_jd(NOON_UTC)


def test_parsed_tle_epoch_carries_utc_offset():
    assert parse_epoch(LINE1).endswith("+00:00")
    assert parse_utc(parse_epoch(LINE1)).date() == NOON_UTC.date()


def test_maneuver_detection_accepts_mixed_epoch_formats():
    before = {"epoch": "2026-07-01T00:00:00", "line1": LINE1, "line2": LINE2}
    after = {"epoch": "2026-07-02T00:00:00+00:00", "line1": LINE1, "line2": LINE2}

    assert detect_maneuver(before, after).dt_hours == 24.0


def test_maneuver_tca_offset_is_respected(monkeypatch):
    seen = []

    def capture(**kwargs):
        seen.append(kwargs["tca_time"])
        raise RuntimeError("stop")
    monkeypatch.setattr("service.maneuver_service.tle_service.get_satrec", lambda _: object())
    monkeypatch.setattr("service.maneuver_service.find_minimal_dv", capture)

    with pytest.raises(RuntimeError):
        maneuver_service.calculate_avoidance_maneuver(1, 2, NOON_IN_ISTANBUL)

    assert seen[0].isoformat() == NOON_UTC.isoformat()
