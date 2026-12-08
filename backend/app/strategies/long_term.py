"""Buy-only strategies for long-term bot entries."""

from decimal import Decimal

from app.domain import Side
from app.strategies.contracts import OrderProposal, StrategyContext


class LongTermDipBuy:
    """Buy a fixed number of shares after a configured daily price decline."""

    strategy_id = "long-dip-buy"

    def __init__(self, drop_percent: Decimal, quantity: Decimal, reference_close: Decimal | None = None) -> None:
        """Configure the dip threshold and shares to buy per trigger.

        Args:
            drop_percent: Required decline from the prior reference close.
            quantity: Shares proposed for each qualifying decline.
            reference_close: Last buy price used as the decline reference, if present.
        """
        if not Decimal("0") < drop_percent <= Decimal("50") or quantity <= 0:
            raise ValueError("Invalid long-term dip-buy configuration")
        self.drop_percent = drop_percent
        self.quantity = quantity
        self.reference_close = reference_close

    def evaluate(self, context: StrategyContext) -> OrderProposal | None:
        """Propose a buy after the latest close falls enough from its predecessor.

        Args:
            context: Symbol and chronological daily bars.

        Returns:
            A buy proposal when the latest daily decline meets the threshold.
        """
        if len(context.bars) < 2:
            return None
        current_close = context.bars[-1].close
        previous_close = self.reference_close or context.bars[-2].close
        if previous_close <= 0:
            return None
        decline_percent = (previous_close - current_close) / previous_close * Decimal("100")
        if decline_percent >= self.drop_percent:
            return OrderProposal(context.symbol, Side.BUY, self.quantity, f"daily price declined {decline_percent:.2f}%", self.strategy_id)
        return None
