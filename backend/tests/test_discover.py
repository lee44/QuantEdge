"""Deterministic Discover screening tests with mocked Alpaca responses."""

from datetime import UTC, datetime, timedelta
from unittest.mock import patch

from app.services.discover import _news_rows, _rising_rows, _trend_row, _trend_rows, build_discover


NOW = datetime(2026, 12, 8, 22, 0, tzinfo=UTC)


def test_rising_today_filters_low_price_and_non_gainers() -> None:
    """Show only positive movers above the declared price floor."""
    response = {
        "last_updated": "2026-12-08T21:58:00Z",
        "gainers": [
            {"symbol": "GOOD", "price": 20, "percent_change": 7.2},
            {"symbol": "PENNY", "price": 0.8, "percent_change": 40},
            {"symbol": "FLAT", "price": 8, "percent_change": 0},
        ],
    }
    rows = _rising_rows(response, NOW)
    assert [row["symbol"] for row in rows] == ["GOOD"]
    assert rows[0]["as_of"] == "2026-12-08T21:58:00Z"
    assert rows[0]["volume"] is None


def test_upward_trend_uses_completed_iex_sessions_and_average_filter() -> None:
    """Exclude an incomplete current candle and calculate seven-session return."""
    dates: list[datetime] = []
    day = NOW - timedelta(days=1)
    while len(dates) < 20:
        if day.weekday() < 5:
            dates.append(day)
        day -= timedelta(days=1)
    bars = [
        {"t": stamp.strftime("%Y-%m-%dT05:00:00Z"), "c": 20 + index, "v": 1000}
        for index, stamp in enumerate(reversed(dates))
    ]
    bars.append({"t": "2026-12-08T05:00:00Z", "c": 1000, "v": 5000})
    with patch("app.services.discover.alpaca_bars", return_value=bars):
        row = _trend_row("GOOD", "key", "secret", NOW.replace(hour=20), "Alpaca SIP movers")
    assert row is not None
    assert row["symbol"] == "GOOD"
    assert row["price"] == 39
    assert row["volume"] == 1000
    assert row["change_percent"] > 2


def test_news_paginates_deduplicates_and_validates_equities() -> None:
    """Count unique linked articles while excluding crypto tags."""
    first = {"news": [
        {"id": 1, "symbols": ["GOOD", "BTCUSD"], "headline": "First", "url": "https://news.test/1", "source": "Publisher", "created_at": "2026-12-08T20:00:00Z"},
    ], "next_page_token": "next"}
    second = {"news": [
        {"id": 1, "symbols": ["GOOD"], "headline": "First", "url": "https://news.test/1", "source": "Publisher", "created_at": "2026-12-08T20:00:00Z"},
        {"id": 2, "symbols": ["GOOD"], "headline": "Second", "url": "https://news.test/2", "source": "Publisher", "created_at": "2026-12-08T21:00:00Z"},
    ], "next_page_token": None}
    def asset(symbol: str, _key: str, _secret: str) -> dict[str, str]:
        """Return deterministic Alpaca equity classifications.

        Args:
            symbol: Requested candidate symbol.
            _key: Unused test key.
            _secret: Unused test secret.

        Returns:
            Alpaca-style asset classification.
        """
        return {"class": "us_equity" if symbol == "GOOD" else "crypto", "status": "active"}

    with patch("app.services.discover._get", side_effect=[first, second]) as get, patch("app.services.discover.get_alpaca_asset", side_effect=asset):
        rows = _news_rows("key", "secret", NOW)
    assert get.call_count == 2
    assert [row["symbol"] for row in rows] == ["GOOD"]
    assert rows[0]["article_count"] == 2
    assert len(rows[0]["articles"]) == 2
    assert "not sentiment" in rows[0]["reason"]


def test_trend_scan_caps_provider_bar_requests() -> None:
    """Keep a broad screener response within the sixteen-symbol budget."""
    symbols = [(f"SYM{index}", "Alpaca SIP movers") for index in range(40)]
    with patch("app.services.discover._trend_row", return_value=None) as trend:
        assert _trend_rows(symbols, "key", "secret", NOW) == []
    assert trend.call_count == 16


def test_section_failure_does_not_replace_other_results_with_synthetic_data() -> None:
    """Keep available sections while reporting denied provider feeds."""
    with patch("app.services.discover._movers", side_effect=OSError("forbidden")), patch("app.services.discover._most_active", return_value={"most_actives": []}), patch("app.services.discover._news_rows", return_value=[]):
        result = build_discover("key", "secret", NOW)
    assert result["source"] == "ALPACA"
    assert result["rising_today"] == []
    assert result["upward_trend"] == []
    assert "rising_today" in result["errors"]
    assert "upward_trend" in result["errors"]
    assert "in_news" not in result["errors"]


def test_news_equities_seed_trend_when_sip_screeners_are_unavailable() -> None:
    """Use the already fetched news symbols for a bounded IEX trend scan."""
    news_row = {"symbol": "GOOD", "article_count": 2, "reason": "Provider news", "as_of": "2026-12-08T21:00:00Z", "articles": []}
    trend_row = {"symbol": "GOOD", "price": 20, "change_percent": 3, "volume": 100, "reason": "Candidate from Alpaca News", "as_of": "2026-12-07T05:00:00Z"}
    with patch("app.services.discover._movers", side_effect=OSError("forbidden")), patch("app.services.discover._most_active", side_effect=OSError("forbidden")), patch("app.services.discover._news_rows", return_value=[news_row]) as news, patch("app.services.discover._trend_rows", return_value=[trend_row]) as trends:
        result = build_discover("key", "secret", NOW)
    news.assert_called_once()
    assert trends.call_args.args[0] == [("GOOD", "Alpaca News")]
    assert result["upward_trend"] == [trend_row]
    assert "upward_trend" not in result["errors"]
