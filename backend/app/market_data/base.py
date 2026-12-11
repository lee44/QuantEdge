"""Market data contract used by simulation and paper trading."""

from typing import Protocol

from app.domain import Bar, Quote


class MarketData(Protocol):
    """Prices and bars required by trading and bot evaluation."""

    def get_quote(self, symbol: str) -> Quote:
        """Return a quote for a symbol.

        Args:
            symbol: Equity ticker.

        Returns:
            Provider quote.
        """
        ...

    def get_bars(self, symbol: str, limit: int = 30) -> list[Bar]:
        """Return chronological bars for a symbol.

        Args:
            symbol: Equity ticker.
            limit: Number of bars requested.

        Returns:
            Chronological bars.
        """
        ...

    def get_daily_bars(self, symbol: str, limit: int = 30) -> list[Bar]:
        """Return completed daily bars in chronological order.

        Args:
            symbol: Equity ticker.
            limit: Number of completed sessions requested.

        Returns:
            Chronological completed daily bars.
        """
        ...
