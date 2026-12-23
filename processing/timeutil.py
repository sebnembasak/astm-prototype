"""UTC helpers. Every datetime in the application is timezone-aware UTC."""

from datetime import datetime, timezone


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def as_utc(value: datetime) -> datetime:
    """Convert to UTC; a naive value is taken to be UTC already."""
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def parse_utc(text: str) -> datetime:
    """Parse an ISO-8601 timestamp into UTC.

    Raises:
        ValueError: If ``text`` is not an ISO-8601 timestamp.
    """
    return as_utc(datetime.fromisoformat(text))
