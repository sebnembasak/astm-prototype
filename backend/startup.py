"""Work queued when the server starts, so that the dashboard never opens on old data."""

from datetime import timedelta

from backend.api.router_conjunctions import run_screening
from backend.api.router_tle import refresh_tles
from backend.config import get_settings
from backend.jobs import JobRunner
from backend.services import Services
from processing.conjunction import EVENT_TYPES
from processing.timeutil import parse_utc, utc_now

MAX_CATALOGUE_AGE = timedelta(hours=12)
# A screening looks two hours ahead; afterwards its encounters are in the past.
MAX_SCREENING_AGE = timedelta(hours=2)


def queue_startup_jobs(services: Services, jobs: JobRunner) -> None:
    """Queue a catalogue refresh and a screening if the stored ones are missing or out of date."""
    # A public demo gets its catalogue from the snapshot alone.
    is_catalogue_old = not get_settings().public_demo and services.tle.is_older_than(MAX_CATALOGUE_AGE)
    if is_catalogue_old:
        refresh_tles(jobs, services)

    alerts, _ = services.conjunction.get_alerts(EVENT_TYPES, 1, 0)
    is_screening_old = not alerts or utc_now() - parse_utc(alerts[0]["created_at"]) > MAX_SCREENING_AGE
    if is_catalogue_old or is_screening_old:
        run_screening(jobs, services)
