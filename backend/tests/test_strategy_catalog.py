from datetime import UTC, datetime, timedelta
from decimal import Decimal
from app.domain import Bar, Side
from app.strategies.catalog import STRATEGY_CATALOG, BreakoutStrategy, RsiReversionStrategy, SmaCrossoverStrategy
from app.strategies.contracts import StrategyContext

def bars() -> tuple[Bar, ...]:
    start = datetime(2024, 1, 1, tzinfo=UTC)
    return tuple(Bar("AAA", start + timedelta(minutes=i), Decimal(str(10 + i)), Decimal(str(11 + i)), Decimal(str(9 + i)), Decimal(str(10 + i)), 100) for i in range(30))

def test_catalog_explains_all_requested_techniques() -> None:
    assert {item.strategy_id for item in STRATEGY_CATALOG} == {"sma-crossover", "rsi-reversion", "macd-trend", "bollinger-reversion", "momentum", "breakout", "volume-confirmed", "atr-volatility", "pairs-spread", "ml-extension"}

def test_concrete_strategies_propose_only_orders() -> None:
    context = StrategyContext("AAA", bars())
    assert SmaCrossoverStrategy(3, 10).evaluate(context) is not None
    assert RsiReversionStrategy().evaluate(context).side is Side.SELL
    assert BreakoutStrategy(5).evaluate(context) is None
