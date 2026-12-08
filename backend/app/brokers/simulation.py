from decimal import Decimal

from app.domain import MONEY, Account, Order, OrderStatus, Position, Side


class SimulatedBroker:
    environment = "SIMULATION"
    def __init__(self) -> None:
        self.account = Account()

    def execute(self, order: Order, price: Decimal) -> Order:
        order.status = OrderStatus.ACCEPTED
        fill_price = price
        value = (order.quantity * fill_price).quantize(MONEY)
        current = self.account.positions.get(order.symbol)
        if order.side is Side.BUY:
            old_quantity = Decimal("0") if current is None else current.quantity
            old_cost = (
                Decimal("0") if current is None else current.quantity * current.average_entry_price
            )
            new_quantity = old_quantity + order.quantity
            self.account.positions[order.symbol] = Position(
                symbol=order.symbol,
                quantity=new_quantity,
                average_entry_price=((old_cost + value) / new_quantity).quantize(MONEY),
            )
            self.account.cash -= value
        else:
            assert current is not None
            current.quantity -= order.quantity
            self.account.cash += value
            if current.quantity == 0:
                del self.account.positions[order.symbol]
        order.filled_quantity = order.quantity
        order.filled_average_price = fill_price
        order.status = OrderStatus.FILLED
        return order

    def submit(self, order: Order, *, idempotency_key: str) -> str:
        self.execute(order, order.limit_price or price_for_simulation(order.symbol))
        return order.client_order_id

    def status(self, broker_order_id: str):
        from app.brokers.base import BrokerOrderStatus
        return BrokerOrderStatus(OrderStatus.FILLED, Decimal("0"), None, None)

    def cancel(self, broker_order_id: str) -> None:
        return None


def price_for_simulation(symbol: str) -> Decimal:
    return Decimal("100")
