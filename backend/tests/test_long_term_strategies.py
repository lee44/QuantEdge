"""Long-term strategies only propose new buy entries."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

from app.domain import Bar, Side
from app.strategies.contracts import StrategyContext
from app.strategies.long_term import LongTermDipBuy


def _context(closes: list[int]) -> StrategyContext:
    """Build daily bars with a known closing price sequence.

    Args:
        closes: Chronological integer closing prices.

    Returns:
        Strategy context with deterministic bars.
    """
    start = datetime(2026, 1, 1, tzinfo=UTC)
    bars = tuple(Bar("AAPL", start + timedelta(days=index), Decimal(close), Decimal(close), Decimal(close), Decimal(close), 100) for index, close in enumerate(closes))
    return StrategyContext("AAPL", bars)


def test_dip_buy_triggers_on_configured_daily_decline() -> None:
    """The buy proposal appears once the completed daily close meets the drop threshold."""
    strategy = LongTermDipBuy(Decimal("2"), Decimal("0.25"))
    proposal = strategy.evaluate(_context([100, 98]))
    assert proposal is not None and proposal.side is Side.BUY and proposal.quantity == Decimal("0.25")
    assert strategy.evaluate(_context([100, 99])) is None


def test_dip_buy_uses_last_entry_as_next_reference() -> None:
    """A later buy needs another drop relative to the previous entry price."""
    strategy = LongTermDipBuy(Decimal("5"), Decimal("1"), Decimal("100"))
    assert strategy.evaluate(_context([98, 96])) is not None
    assert strategy.evaluate(_context([96, 95])) is None
