from decimal import Decimal

from app.domain import Side
from app.indicators import ema
from app.strategies.contracts import OrderProposal, Strategy, StrategyContext


class EmaTrendStrategy:
    strategy_id = "ema-trend"

    def __init__(self, fast_period: int = 5, slow_period: int = 20, quantity: Decimal = Decimal("1")) -> None:
        if fast_period <= 0 or slow_period <= fast_period or quantity <= 0:
            raise ValueError("invalid EMA strategy configuration")
        self.fast_period, self.slow_period, self.quantity = fast_period, slow_period, quantity

    def evaluate(self, context: StrategyContext) -> OrderProposal | None:
        fast, slow = ema(context.bars, self.fast_period), ema(context.bars, self.slow_period)
        if fast is None or slow is None:
            return None
        if fast > slow:
            return OrderProposal(context.symbol, Side.BUY, self.quantity, "fast EMA above slow EMA", self.strategy_id)
        if fast < slow:
            return OrderProposal(context.symbol, Side.SELL, self.quantity, "fast EMA below slow EMA", self.strategy_id)
        return None
