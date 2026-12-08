"""Paper bot market data must come from Alpaca and fail closed."""

from datetime import UTC, datetime, timedelta
from unittest.mock import patch

import pytest

from app.market_data.alpaca_paper import AlpacaPaperMarketData


def test_paper_quote_uses_alpaca_and_rejects_stale_prices() -> None:
    """A stale broker quote cannot authorize a paper order."""
    provider = AlpacaPaperMarketData("key", "secret")
    with patch("app.market_data.alpaca_paper.alpaca_quote", return_value={"bp": "100", "ap": "101", "t": datetime.now(UTC).isoformat()}):
        quote = provider.get_quote("aapl")
    assert quote.source == "ALPACA_IEX"
    assert quote.symbol == "AAPL"
    with (
        patch("app.market_data.alpaca_paper.alpaca_quote", return_value={"bp": "100", "ap": "101", "t": (datetime.now(UTC) - timedelta(minutes=6)).isoformat()}),
        pytest.raises(ValueError, match="stale"),
    ):
        provider.get_quote("AAPL")
    with patch("app.market_data.alpaca_paper.alpaca_quote", return_value={"bp": "100", "ap": "101", "t": (datetime.now(UTC) - timedelta(minutes=6)).isoformat()}):
        assert provider.get_quote("AAPL", require_fresh=False).source == "ALPACA_IEX"


def test_paper_bars_require_completed_provider_history() -> None:
    """A forming daily candle cannot drive a bot signal."""
    provider = AlpacaPaperMarketData("key", "secret")
    yesterday = (datetime.now(UTC) - timedelta(days=1)).isoformat()
    today = datetime.now(UTC).isoformat()
    rows = [{"t": stamp, "o": 100, "h": 102, "l": 99, "c": 101, "v": 200} for stamp in (yesterday, today)]
    with patch("app.market_data.alpaca_paper.alpaca_bars", return_value=rows):
        bars = provider.get_bars("AAPL", 1)
    assert len(bars) == 1
    assert bars[0].source == "ALPACA_IEX"
    with patch("app.market_data.alpaca_paper.alpaca_bars", return_value=rows), pytest.raises(ValueError, match="completed"):
        provider.get_bars("AAPL", 2)
