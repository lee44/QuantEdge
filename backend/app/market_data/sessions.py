"""US equity session helpers shared by daily market-data providers."""

from datetime import UTC, date, datetime, time
from zoneinfo import ZoneInfo

NEW_YORK = ZoneInfo("America/New_York")
SESSION_CLOSE = time(16, 0)
SESSION_OPEN = time(9, 30)


def session_date(timestamp: datetime) -> date:
    """Return the New York calendar date associated with a market timestamp.

    Args:
        timestamp: A timezone-aware market timestamp.

    Returns:
        The timestamp's New York session date.
    """
    aware = timestamp.replace(tzinfo=UTC) if timestamp.tzinfo is None else timestamp
    return aware.astimezone(NEW_YORK).date()


def is_completed_daily_bar(timestamp: datetime, now: datetime | None = None) -> bool:
    """Check whether a daily bar's New York session has closed.

    Args:
        timestamp: Daily bar timestamp, whose New York date identifies its session.
        now: Current time; defaults to the current UTC time.

    Returns:
        Whether the bar belongs to a completed session.
    """
    current = now or datetime.now(UTC)
    current = current.replace(tzinfo=UTC) if current.tzinfo is None else current
    eastern_now = current.astimezone(NEW_YORK)
    bar_date = session_date(timestamp)
    return bar_date < eastern_now.date() or (
        bar_date == eastern_now.date() and eastern_now.time().replace(tzinfo=None) >= SESSION_CLOSE
    )
