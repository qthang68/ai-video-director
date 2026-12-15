"""Fail-closed freshness checks for SQLite provider observations."""

from datetime import UTC, datetime


def check_freshness(observed_at, *, max_age_seconds=300, now=None):
    if type(max_age_seconds) is not int or not 1 <= max_age_seconds <= 86400:
        return False
    try:
        seen = datetime.fromisoformat(observed_at)
        current = now or datetime.now(UTC)
        if seen.tzinfo is None or current.tzinfo is None:
            return False
        age = (current - seen).total_seconds()
        return 0 <= age <= max_age_seconds
    except (ValueError, TypeError, AttributeError):
        return False
