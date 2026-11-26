from datetime import UTC, datetime, timedelta
from decimal import Decimal

from app.domain import MONEY, Bar, Quote


class SimulatedMarketData:
    """Deterministic prices make local development and tests reproducible."""

    _prices = {
        "AAPL": Decimal("228.20"),
        "MSFT": Decimal("425.60"),
        "NVDA": Decimal("141.25"),
        "SPY": Decimal("599.10"),
        "TSLA": Decimal("338.75"),
    }

    def symbols(self) -> list[str]:
        return sorted(self._prices)

    def get_quote(self, symbol: str) -> Quote:
        normalized = symbol.upper().strip()
        try:
            last = self._prices[normalized]
        except KeyError as exc:
            raise KeyError(f"Unknown simulated symbol: {normalized}") from exc
        return Quote(
            symbol=normalized,
            bid=last - Decimal("0.02"),
            ask=last + Decimal("0.02"),
            last=last,
            timestamp=datetime.now(UTC),
        )

    def get_bars(self, symbol: str, limit: int = 30) -> list[Bar]:
        """Return reproducible daily OHLCV bars ending at the current simulated quote."""
        normalized = symbol.upper().strip()
        try:
            current = self._prices[normalized]
        except KeyError as exc:
            raise KeyError(f"Unknown simulated symbol: {normalized}") from exc

        symbol_seed = sum(ord(character) for character in normalized)
        closes: list[Decimal] = [current]
        for offset in range(1, limit):
            direction = Decimal(((symbol_seed + offset * 7) % 9) - 4)
            change = direction * Decimal("0.0035")
            prior = (closes[-1] / (Decimal("1") + change)).quantize(MONEY)
            closes.append(max(prior, Decimal("0.01")))
        closes.reverse()

        today = datetime.now(UTC).replace(hour=21, minute=0, second=0, microsecond=0)
        bars: list[Bar] = []
        for index, close in enumerate(closes):
            open_price = closes[index - 1] if index else close
            spread = max(close * Decimal("0.006"), Decimal("0.05")).quantize(MONEY)
            bars.append(
                Bar(
                    symbol=normalized,
                    timestamp=today - timedelta(days=limit - index - 1),
                    open=open_price,
                    high=(max(open_price, close) + spread).quantize(MONEY),
                    low=max(min(open_price, close) - spread, Decimal("0.01")).quantize(MONEY),
                    close=close,
                    volume=500_000 + ((symbol_seed * 997 + index * 104_729) % 4_500_000),
                )
            )
        return bars
