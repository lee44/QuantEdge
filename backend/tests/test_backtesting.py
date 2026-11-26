from datetime import UTC, datetime, timedelta
from decimal import Decimal

from app.backtesting.engine import BacktestEngine, BacktestConfig
from app.backtesting.metrics import calculate_metrics
from app.domain import Bar, Side
from app.strategies.contracts import OrderProposal, StrategyContext

class BuyOnce:
    strategy_id = "buy-once"
    def __init__(self) -> None: self.done = False
    def evaluate(self, context: StrategyContext) -> OrderProposal | None:
        if self.done: return None
        self.done = True
        return OrderProposal(context.symbol, Side.BUY, Decimal("1"), "test", self.strategy_id)

def bars(symbol: str) -> list[Bar]:
    start = datetime(2024, 1, 1, tzinfo=UTC)
    return [Bar(symbol, start + timedelta(days=i), Decimal(str(10 + i)), Decimal(str(11 + i)), Decimal(str(9 + i)), Decimal(str(10 + i)), 100) for i in range(5)]

def test_backtest_fills_on_next_bar_open_and_supports_multiple_symbols() -> None:
    result = BacktestEngine(BacktestConfig(initial_cash=Decimal("100"))).run({"AAA": bars("AAA"), "BBB": bars("BBB")}, BuyOnce())
    assert result.trades[0].price == Decimal("11")
    assert result.metrics.trade_count == 1
    assert result.equity_curve[-1] > result.equity_curve[0]

def test_metrics_drawdown_and_return() -> None:
    metrics = calculate_metrics([Decimal("100"), Decimal("110"), Decimal("99")], 1, 2)
    assert metrics.total_return == Decimal("-0.01")
    assert metrics.max_drawdown == Decimal("-0.1")
