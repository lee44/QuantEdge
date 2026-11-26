from __future__ import annotations

from collections.abc import Awaitable, Callable
from decimal import Decimal

from app.brokers.simulation import SimulatedBroker
from app.domain import MONEY, Account, Order, OrderStatus, OrderType, Side
from app.market_data.simulation import SimulatedMarketData
from app.risk.service import RiskDecision, RiskService

EventPublisher = Callable[[dict[str, object]], Awaitable[None]]


class TradingService:
    def __init__(
        self,
        market_data: SimulatedMarketData,
        broker: SimulatedBroker,
        risk: RiskService,
        publish: EventPublisher,
    ) -> None:
        self.market_data = market_data
        self.broker = broker
        self.risk = risk
        self.publish = publish
        self.orders: dict[str, Order] = {}
        self.idempotency_index: dict[str, str] = {}

    async def submit_order(
        self,
        *,
        symbol: str,
        side: Side,
        quantity: Decimal,
        order_type: OrderType,
        idempotency_key: str,
        limit_price: Decimal | None = None,
    ) -> tuple[Order, RiskDecision, bool]:
        existing_id = self.idempotency_index.get(idempotency_key)
        if existing_id:
            existing = self.orders[existing_id]
            if (existing.symbol != symbol.upper().strip() or existing.side is not side
                    or existing.quantity != quantity or existing.order_type is not order_type
                    or existing.limit_price != limit_price):
                raise ValueError("Idempotency key was already used for a different order")
            approved = existing.status is not OrderStatus.RISK_REJECTED
            reasons = () if approved or existing.rejection_reason is None else (existing.rejection_reason,)
            return existing, RiskDecision(approved, reasons, self._order_value(existing)), True
        quote = self.market_data.get_quote(symbol)
        order = Order(symbol=quote.symbol, side=side, quantity=quantity, order_type=order_type,
                      idempotency_key=idempotency_key, limit_price=limit_price)
        self.orders[order.id] = order
        self.idempotency_index[idempotency_key] = order.id
        price = quote.ask if side is Side.BUY else quote.bid
        decision = self.risk.evaluate(order, price, self.broker.account)
        if not decision.approved:
            order.status = OrderStatus.RISK_REJECTED
            order.rejection_reason = "; ".join(decision.reasons)
        elif order_type is OrderType.LIMIT and not self._limit_marketable(order, quote.bid, quote.ask):
            order.status = OrderStatus.ACCEPTED
        else:
            order.status = OrderStatus.APPROVED
            self.broker.execute(order, price)
        await self.publish({"type": "order.updated", "order_id": order.id, "status": order.status})
        return order, decision, False

    async def cancel_order(self, order_id: str) -> Order:
        order = self.orders[order_id]
        if order.status is not OrderStatus.ACCEPTED:
            raise ValueError(f"Order in {order.status} state cannot be canceled")
        order.status = OrderStatus.CANCELED
        await self.publish({"type": "order.updated", "order_id": order.id, "status": order.status})
        return order

    def _limit_marketable(self, order: Order, bid: Decimal, ask: Decimal) -> bool:
        assert order.limit_price is not None
        return order.limit_price >= ask if order.side is Side.BUY else order.limit_price <= bid

    def _order_value(self, order: Order) -> Decimal:
        price = order.filled_average_price or order.limit_price or Decimal("0")
        return (order.quantity * price).quantize(MONEY)

    def account(self) -> Account:
        return self.broker.account

