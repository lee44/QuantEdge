"""Alpaca Markets detail response mapping."""

from unittest.mock import patch

from app.services.alpaca_market import alpaca_bars, alpaca_hourly_bars, alpaca_intraday_bars, alpaca_quote, alpaca_snapshot


def test_alpaca_quote_reads_iex_bid_and_ask() -> None:
    """Use Alpaca's latest IEX quote endpoint for a selected ticker."""
    with patch("app.services.alpaca_market._get", return_value={"quote": {"bp": 101.2, "ap": 101.3}}) as get:
        assert alpaca_quote("AAPL", "key", "secret") == {"bp": 101.2, "ap": 101.3}
    assert get.call_args.args == ("/v2/stocks/AAPL/quotes/latest?feed=iex", "key", "secret")


def test_alpaca_bars_returns_recent_daily_bars_in_chart_order() -> None:
    """Request recent IEX bars and reverse Alpaca's descending response."""
    response = {"bars": [{"t": "2026-12-04", "c": 102}, {"t": "2026-12-03", "c": 101}]}
    with patch("app.services.alpaca_market._get", return_value=response) as get:
        assert [bar["c"] for bar in alpaca_bars("AAPL", "key", "secret")] == [101, 102]
    assert "sort=desc" in get.call_args.args[0]
    assert "feed=iex" in get.call_args.args[0]
    assert "limit=400" in get.call_args.args[0]


def test_alpaca_snapshot_preserves_all_sections() -> None:
    """Keep complete snapshot objects for the ticker detail view."""
    response = {"latestTrade": {"p": 101.4, "s": 25}, "latestQuote": {"bp": 101.3}, "minuteBar": {"v": 10}}
    with patch("app.services.alpaca_market._get", return_value=response) as get:
        assert alpaca_snapshot("AAPL", "key", "secret") == response
    assert get.call_args.args == ("/v2/stocks/AAPL/snapshot?feed=iex", "key", "secret")


def test_alpaca_intraday_bars_use_iex_and_short_period_timeframes() -> None:
    """Keep intraday history provider-sourced and chronological."""
    response = {"bars": [{"t": "2026-12-07T15:15:00Z", "c": 102}, {"t": "2026-12-07T15:00:00Z", "c": 101}]}
    with patch("app.services.alpaca_market._get", return_value=response) as get:
        for period, timeframe in (("today", "1Min"), ("7d", "15Min")):
            assert [bar["c"] for bar in alpaca_intraday_bars("AAPL", period, "key", "secret")] == [101, 102]
            path = get.call_args.args[0]
            assert f"timeframe={timeframe}" in path
            assert "feed=iex" in path
            assert "limit=1000" in path


def test_today_uses_latest_eastern_session_when_new_session_has_no_bars() -> None:
    """Keep the previous session visible after the Eastern calendar rolls over."""
    response = {"bars": [
        {"t": "2026-12-08T14:31:00Z", "c": 103},
        {"t": "2026-12-07T20:59:00Z", "c": 102},
        {"t": "2026-12-07T14:30:00Z", "c": 101},
    ]}
    with patch("app.services.alpaca_market._get", return_value=response):
        assert [bar["c"] for bar in alpaca_intraday_bars("AAPL", "today", "key", "secret")] == [103]
    with patch("app.services.alpaca_market._get", return_value={"bars": response["bars"][1:]}):
        assert [bar["c"] for bar in alpaca_intraday_bars("AAPL", "today", "key", "secret")] == [101, 102]


def test_intraday_accepts_alpaca_null_bars() -> None:
    """Treat Alpaca's no-trades response as an empty series."""
    with patch("app.services.alpaca_market._get", return_value={"bars": None}):
        assert alpaca_intraday_bars("AAPL", "today", "key", "secret") == []


def test_alpaca_hourly_bars_use_iex_and_drop_incomplete_bar() -> None:
    """Supply completed provider hourly candles to Kronos."""
    from datetime import UTC, datetime, timedelta
    from zoneinfo import ZoneInfo

    now = datetime.now(UTC)
    eastern = ZoneInfo("America/New_York")
    session = now.astimezone(eastern) - timedelta(days=1)
    while session.weekday() >= 5:
        session -= timedelta(days=1)
    complete = session.replace(hour=10, minute=0, second=0, microsecond=0).astimezone(UTC)
    incomplete = now.replace(minute=0, second=0, microsecond=0)
    response = {"bars": [{"t": incomplete.isoformat(), "c": 103}, {"t": complete.isoformat(), "c": 101}]}
    with patch("app.services.alpaca_market._get", return_value=response) as get:
        bars = alpaca_hourly_bars("AAPL", "key", "secret")
    assert [bar["c"] for bar in bars] == [101]
    assert "timeframe=1Hour" in get.call_args.args[0]
    assert "feed=iex" in get.call_args.args[0]
