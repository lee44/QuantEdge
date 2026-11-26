from datetime import UTC, datetime
from decimal import Decimal

from app.domain import Quote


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

