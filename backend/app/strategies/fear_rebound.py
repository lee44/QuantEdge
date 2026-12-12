"""Deterministic market confirmation for a local news fear assessment."""

from __future__ import annotations

from datetime import UTC, datetime, time, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any

from app.market_data.sessions import NEW_YORK, session_date
from app.services.fear_news import FearNewsAssessment

ENTRY_START = time(10, 15)
EXIT_START = time(15, 45)
SESSION_END = time(15, 55)


def _decimal(value: object) -> Decimal:
    """Parse a finite positive provider number.

    Args:
        value: Raw provider value.

    Returns:
        Positive finite decimal.

    Raises:
        ValueError: Number is missing or invalid.
    """
    try:
        number = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValueError("Invalid market number") from exc
    if not number.is_finite() or number <= 0:
        raise ValueError("Invalid market number")
    return number


def _bar_time(bar: dict[str, Any]) -> datetime:
    """Parse an aware Alpaca bar timestamp.

    Args:
        bar: Raw Alpaca bar.

    Returns:
        UTC timestamp.

    Raises:
        ValueError: Timestamp is missing or naive.
    """
    value = datetime.fromisoformat(str(bar["t"]).replace("Z", "+00:00"))
    if value.tzinfo is None:
        raise ValueError("Market timestamp has no timezone")
    return value.astimezone(UTC)


def entry_signal(assessment: FearNewsAssessment, daily_bars: list[dict[str, Any]], minute_bars: list[dict[str, Any]], quote_at: datetime, now: datetime) -> bool:
    """Require strong fear plus a growing stock with a confirmed intraday rebound.

    Args:
        assessment: Validated local model evidence.
        daily_bars: Chronological Alpaca daily bars.
        minute_bars: Chronological Alpaca minute bars.
        quote_at: Timestamp of the current provider quote.
        now: UTC evaluation instant.

    Returns:
        Whether a new same-day long entry is supported.
    """
    eastern = now.astimezone(NEW_YORK)
    if eastern.weekday() >= 5 or not ENTRY_START <= eastern.time().replace(tzinfo=None) < EXIT_START:
        return False
    if assessment.fear < 70 or assessment.uncertainty < 60 or assessment.transient < 60:
        return False
    if not timedelta(0) <= now - assessment.latest_at <= timedelta(minutes=60) or not timedelta(0) <= now - quote_at <= timedelta(minutes=3):
        return False
    completed_daily = [bar for bar in daily_bars if session_date(_bar_time(bar)) < eastern.date()]
    if len(completed_daily) < 6:
        return False
    closes = [_decimal(bar["c"]) for bar in completed_daily[-6:]]
    # Historical price growth is a proxy for trend; headlines do not establish fundamentals.
    if closes[-1] <= closes[0] * Decimal("1.02") or closes[-1] <= closes[-2]:
        return False
    today = [bar for bar in minute_bars if session_date(_bar_time(bar)) == eastern.date() and time(9, 30) <= _bar_time(bar).astimezone(NEW_YORK).time().replace(tzinfo=None) < time(16) and _bar_time(bar) + timedelta(minutes=1) <= now]
    if len(today) < 25 or now - _bar_time(today[-1]) > timedelta(minutes=4):
        return False
    open_price = _decimal(today[0]["o"])
    latest_close = _decimal(today[-1]["c"])
    low = min(_decimal(bar["l"]) for bar in today)
    if low > open_price * Decimal("0.995") or latest_close < low * Decimal("1.003"):
        return False
    recent_volume = sum(int(bar["v"]) for bar in today[-5:])
    baseline_volume = sum(int(bar["v"]) for bar in today[-25:-5])
    return min(recent_volume, baseline_volume) > 0 and Decimal(recent_volume) / 5 >= Decimal(baseline_volume) / 20 * Decimal("1.25")
