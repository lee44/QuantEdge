from dataclasses import dataclass
from decimal import Decimal

from app.domain import Account, Order, Side


@dataclass(frozen=True, slots=True)
class RiskDecision:
    approved: bool
    reasons: tuple[str, ...]
    estimated_notional: Decimal


class RiskService:
    def __init__(
        self,
        *,
        max_order_notional: Decimal,
        max_position_percent: Decimal,
        max_order_quantity: Decimal,
        max_open_orders: int = 20,
    ) -> None:
        """Initialize the instance.

        Args:
        max_order_notional: The max order notional value.
        max_position_percent: The max position percent value.
        max_order_quantity: The max order quantity value.
        max_open_orders: The max open orders value.
        """
        self.max_order_notional = max_order_notional
        self.max_position_percent = max_position_percent
        self.max_order_quantity = max_order_quantity
        self.max_open_orders = max_open_orders
        self.kill_switch_active = False

    def evaluate(self, order: Order, price: Decimal, account: Account, *, limits: tuple[Decimal, Decimal, Decimal] | None = None, open_order_count: int = 0) -> RiskDecision:
        max_order_notional, max_position_percent, max_order_quantity = limits or (self.max_order_notional, self.max_position_percent, self.max_order_quantity)
        notional = order.quantity * price
        reasons: list[str] = []
        if self.kill_switch_active:
            reasons.append("Global kill switch is active")
        if open_order_count >= self.max_open_orders:
            reasons.append("Open order limit has been reached")
        if order.quantity <= 0:
            reasons.append("Quantity must be positive")
        if order.quantity > max_order_quantity:
            reasons.append("Quantity exceeds configured maximum")
        if notional > max_order_notional:
            reasons.append("Order notional exceeds configured maximum")
        if order.side is Side.BUY:
            if notional > account.cash:
                reasons.append("Insufficient buying power")
            equity = account.cash + sum(
                position.quantity * position.average_entry_price
                for position in account.positions.values()
            )
            current = account.positions.get(order.symbol)
            current_value = Decimal("0") if current is None else current.quantity * price
            if equity > 0 and (current_value + notional) / equity * 100 > max_position_percent:
                reasons.append("Resulting position concentration exceeds configured maximum")
        else:
            position = account.positions.get(order.symbol)
            if position is None or position.quantity < order.quantity:
                reasons.append("Short selling is disabled; sell quantity exceeds position")
        return RiskDecision(not reasons, tuple(reasons), notional)
