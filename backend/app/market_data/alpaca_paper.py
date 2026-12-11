"""Current Alpaca IEX prices and completed daily bars for paper trading."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

from app.domain import Bar, Quote
from app.market_data.sessions import is_completed_daily_bar
from app.services.alpaca_market import alpaca_bars, alpaca_quote


class AlpacaPaperMarketData:
    """Fail closed when provider prices or history are unavailable."""

    def __init__(self, api_key: str, secret_key: str) -> None:
        """Store server-side credentials for paper market data.

        Args:
            api_key: Alpaca API key.
            secret_key: Alpaca secret key.
        """
        self.api_key = api_key
        self.secret_key = secret_key

    def get_quote(self, symbol: str, *, require_fresh: bool = True) -> Quote:
        """Read an IEX bid and ask, enforcing freshness for execution.

        Args:
            symbol: Equity ticker.
            require_fresh: Reject old quotes when evaluating an order.

        Returns:
            Provider-sourced quote.
        """
        normalized = symbol.upper().strip()
        raw = alpaca_quote(normalized, self.api_key, self.secret_key)
        bid, ask = Decimal(str(raw["bp"])), Decimal(str(raw["ap"]))
        if bid <= 0 or ask <= 0 or bid > ask:
            raise ValueError("Alpaca IEX quote is unavailable or invalid")
        timestamp = datetime.fromisoformat(str(raw["t"]).replace("Z", "+00:00")).astimezone(UTC)
        if require_fresh and datetime.now(UTC) - timestamp > timedelta(minutes=5):
            raise ValueError("Alpaca IEX quote is stale")
        return Quote(normalized, bid, ask, (bid + ask) / 2, timestamp, "ALPACA_IEX")

    def get_bars(self, symbol: str, limit: int = 30) -> list[Bar]:
        """Read completed Alpaca IEX daily bars.

        Args:
            symbol: Equity ticker.
            limit: Required number of completed bars.

        Returns:
            Chronological provider-sourced bars.
        """
        normalized = symbol.upper().strip()
        now = datetime.now(UTC)
        bars = []
        for raw in alpaca_bars(normalized, self.api_key, self.secret_key):
            timestamp = datetime.fromisoformat(str(raw["t"]).replace("Z", "+00:00")).astimezone(UTC)
            # Session dates follow New York time and today's candle is usable only after 4 p.m. ET.
            if not is_completed_daily_bar(timestamp, now):
                continue
            bars.append(Bar(normalized, timestamp, Decimal(str(raw["o"])), Decimal(str(raw["h"])), Decimal(str(raw["l"])), Decimal(str(raw["c"])), int(str(raw["v"])), "ALPACA_IEX"))
        if len(bars) < limit:
            raise ValueError(f"Only {len(bars)} completed Alpaca bars available; need {limit}")
        return bars[-limit:]

    def get_daily_bars(self, symbol: str, limit: int = 30) -> list[Bar]:
        """Return completed daily Alpaca bars for bot evaluation.

        Args:
            symbol: Equity ticker.
            limit: Number of completed sessions requested.

        Returns:
            Chronological completed daily bars.
        """
        return self.get_bars(symbol, limit)
