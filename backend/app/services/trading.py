from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from decimal import Decimal

from app.brokers.base import BrokerAdapter
from app.domain import MONEY, Account, Order, OrderStatus, OrderType, Side
from app.market_data.base import MarketData
from app.repositories.trading import TradingRepository
from app.risk.service import RiskDecision, RiskService

EventPublisher = Callable[[dict[str, object]], Awaitable[None]]


class TradingService:
    def __init__(
        self,
        market_data: MarketData,
        broker: BrokerAdapter,
        risk: RiskService,
        repository: TradingRepository,
        publish: EventPublisher,
        environment: str = "SIMULATION",
    ) -> None:
        """Initialize the instance.

        Args:
        market_data: The market data value.
        broker: The broker value.
        risk: The risk value.
        repository: The repository value.
        publish: The publish value.
        environment: The environment value.
        """
        self.market_data = market_data
        self.broker = broker
        self.risk = risk
        self.repository = repository
        self.publish = publish
        self._lock = asyncio.Lock()
        self.environment = environment

    async def submit_order(
        self,
        *,
        symbol: str,
        side: Side,
        quantity: Decimal,
        order_type: OrderType,
        idempotency_key: str,
        limit_price: Decimal | None = None,
        user_id: str,
    ) -> tuple[Order, RiskDecision, bool]:
        """Submit order.

        Args:
        symbol: The symbol value.
        side: The side value.
        quantity: The quantity value.
        order_type: The order type value.
        idempotency_key: The idempotency key value.
        limit_price: The limit price value.
        user_id: The user id value.

        Returns:
        The resulting value.
        """
        async with self._lock:
            return await self._submit_locked(
                symbol=symbol,
                side=side,
                quantity=quantity,
                order_type=order_type,
                idempotency_key=idempotency_key,
                limit_price=limit_price,
                user_id=user_id,
            )

    async def _submit_locked(
        self,
        *,
        symbol: str,
        side: Side,
        quantity: Decimal,
        order_type: OrderType,
        idempotency_key: str,
        limit_price: Decimal | None,
        user_id: str,
    ) -> tuple[Order, RiskDecision, bool]:
        """Submit locked.

        Args:
        symbol: The symbol value.
        side: The side value.
        quantity: The quantity value.
        order_type: The order type value.
        idempotency_key: The idempotency key value.
        limit_price: The limit price value.
        user_id: The user id value.

        Returns:
        The resulting value.
        """
        existing = self.repository.find_by_idempotency(user_id, idempotency_key)
        if existing is not None:
            if existing.symbol != symbol.upper().strip() or existing.side is not side or existing.quantity != quantity or existing.order_type is not order_type or existing.limit_price != limit_price:
                raise ValueError("Idempotency key was already used for a different order")
            approved = existing.status is not OrderStatus.RISK_REJECTED
            reasons = () if approved or existing.rejection_reason is None else (existing.rejection_reason,)
            return existing, RiskDecision(approved, reasons, self._order_value(existing)), True
        quote = self.market_data.get_quote(symbol)
        order = Order(
            symbol=quote.symbol,
            side=side,
            quantity=quantity,
            order_type=order_type,
            idempotency_key=idempotency_key,
            limit_price=limit_price,
        )
        account, kill_switch = self.repository.load_account(user_id)
        if self.environment == "PAPER":
            risk_account = self.broker.account()  # type: ignore[attr-defined]
        else:
            self.broker.account = account  # type: ignore[attr-defined]
            risk_account = account
        self.risk.kill_switch_active = kill_switch
        price = quote.ask if side is Side.BUY else quote.bid
        profile = self.repository.risk_profile(user_id)
        decision = (
            self.risk.evaluate(order, price, risk_account, limits=profile, open_order_count=self.repository.open_order_count(user_id))
            if profile
            else self.risk.evaluate(order, price, risk_account, open_order_count=self.repository.open_order_count(user_id))
        )
        if not decision.approved:
            order.status = OrderStatus.RISK_REJECTED
            order.rejection_reason = "; ".join(decision.reasons)
        elif order_type is OrderType.LIMIT and not self._limit_marketable(order, quote.bid, quote.ask):
            order.status = OrderStatus.ACCEPTED
        else:
            order.status = OrderStatus.APPROVED
            if self.environment == "SIMULATION":
                self.broker.execute(order, price)  # type: ignore[attr-defined]
            else:
                order.broker_order_id = self.broker.submit(order, idempotency_key=idempotency_key)
                order.status = OrderStatus.SUBMITTED
        self.repository.save(user_id, order, account, "order.updated", risk_approved=decision.approved, risk_reasons=decision.reasons)
        await self.publish({"type": "order.updated", "user_id": user_id, "order_id": order.id, "status": order.status.value})
        return order, decision, False

    async def cancel_order(self, order_id: str, user_id: str) -> Order:
        order = self.repository.get_order(user_id, order_id)
        if order is None:
            raise KeyError(order_id)
        if order.status is not OrderStatus.ACCEPTED:
            raise ValueError(f"Order in {order.status} state cannot be canceled")
        order.status = OrderStatus.CANCELED
        account, _ = self.repository.load_account(user_id)
        self.repository.save(user_id, order, account, "order.canceled")
        await self.publish({"type": "order.updated", "order_id": order.id, "status": order.status})
        return order

    def _limit_marketable(self, order: Order, bid: Decimal, ask: Decimal) -> bool:
        assert order.limit_price is not None
        return order.limit_price >= ask if order.side is Side.BUY else order.limit_price <= bid

    def _order_value(self, order: Order) -> Decimal:
        price = order.filled_average_price or order.limit_price or Decimal("0")
        return (order.quantity * price).quantize(MONEY)

    def account(self, user_id: str) -> Account:
        """Load the account for the active trading environment.

        Args:
            user_id: Authenticated user identifier.

        Returns:
            The provider account for paper trading or the persisted account for simulation.
        """
        if self.environment == "PAPER" and hasattr(self.broker, "account"):
            return self.broker.account()  # type: ignore[attr-defined]
        return self.repository.load_account(user_id)[0]

    def orders(self, user_id: str) -> list[Order]:
        return self.repository.list_orders(user_id)

    def paper_order_history(self) -> list[dict[str, str | None]]:
        """Read orders from the configured Alpaca paper account.

        Returns:
            The broker's account-wide order history.
        """
        if self.environment != "PAPER" or not hasattr(self.broker, "order_history"):
            raise RuntimeError("Alpaca paper history is unavailable in simulation")
        return self.broker.order_history()  # type: ignore[attr-defined]

    def set_kill_switch(self, user_id: str, active: bool) -> None:
        self.repository.set_kill_switch(user_id, active)

    def reconcile(self) -> None:
        for user_id, order in self.repository.pending_orders():
            if not order.broker_order_id:
                continue
            state = self.broker.status(order.broker_order_id)
            if state.status is OrderStatus.FILLED and state.price is not None and state.quantity > 0:
                self.repository.apply_fill(user_id, order, state.quantity, state.price, state.execution_id)
            elif state.status in (OrderStatus.CANCELED, OrderStatus.REJECTED):
                order.status = state.status
                self.repository.save(user_id, order, self.repository.load_account(user_id)[0], "order.reconciled")
