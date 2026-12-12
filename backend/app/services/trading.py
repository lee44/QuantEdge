from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from decimal import Decimal
from sqlalchemy.exc import IntegrityError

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
        selection_guard: Callable[[str, str], bool] | None = None,
    ) -> None:
        """Initialize the instance.

        Args:
        market_data: The market data value.
        broker: The broker value.
        risk: The risk value.
        repository: The repository value.
        publish: The publish value.
        environment: The environment value.
        selection_guard: Optional check that this environment is still selected.
        """
        self.market_data = market_data
        self.broker = broker
        self.risk = risk
        self.repository = repository
        self.publish = publish
        self._lock = asyncio.Lock()
        self.environment = environment
        self.selection_guard = selection_guard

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
        quote = self.quote(symbol)
        order = Order(
            symbol=quote.symbol,
            side=side,
            quantity=quantity,
            order_type=order_type,
            idempotency_key=idempotency_key,
            limit_price=limit_price,
        )
        account, kill_switch = self.repository.load_account(user_id)
        if side is Side.SELL:
            releasing_bot_id = None
            if idempotency_key.startswith("bot:") and idempotency_key.endswith(":exit"):
                releasing_bot_id = idempotency_key.split(":", 2)[1]
            reserved, releasing = self.repository.reserved_fear_quantity(user_id, quote.symbol, releasing_bot_id)
            held = account.positions.get(quote.symbol)
            available = (held.quantity if held is not None else Decimal("0")) - reserved + releasing
            if quantity > available or (releasing_bot_id is not None and quantity > releasing):
                raise ValueError("Sell would use shares reserved for a fear rebound bot")
        if self.environment in {"PAPER", "LIVE"}:
            bound_id = self.repository.bound_broker_account(user_id)
            if not bound_id or self.broker.account_id() != bound_id:  # type: ignore[attr-defined]
                raise ValueError("Broker account binding changed; trading is unavailable")
            risk_account = self.broker.account()  # type: ignore[attr-defined]
            if account.cash != risk_account.cash or account.positions != risk_account.positions:
                raise ValueError("Broker account differs from the local ledger; reconcile before trading")
            risk_account = Account(
                cash=min(risk_account.cash, self.broker.buying_power()),  # type: ignore[attr-defined]
                starting_equity=risk_account.starting_equity,
                positions=risk_account.positions,
            )
        else:
            self.broker.account = account  # type: ignore[attr-defined]
            risk_account = account
        self.risk.kill_switch_active = kill_switch
        price = quote.ask if side is Side.BUY else quote.bid
        if order_type is OrderType.LIMIT and limit_price is not None:
            # A buy may fill up to its limit; use the larger notional for risk.
            price = max(price, limit_price)
        raw_profile = self.repository.risk_profile(user_id)
        profile = (
            (Decimal(str(raw_profile[0])), Decimal(str(raw_profile[1])), Decimal(str(raw_profile[2])))
            if raw_profile else None
        )
        open_order_count = self.repository.open_order_count(user_id)
        if self.environment in {"PAPER", "LIVE"}:
            # Counting both sources is conservative: a broker order already in
            # the ledger may be counted twice, but external orders are included.
            open_order_count += self.broker.open_order_count()  # type: ignore[attr-defined]
        decision = (
            self.risk.evaluate(order, price, risk_account, limits=profile, open_order_count=open_order_count)
            if profile
            else self.risk.evaluate(order, price, risk_account, open_order_count=open_order_count)
        )
        if not decision.approved:
            order.status = OrderStatus.RISK_REJECTED
            order.rejection_reason = "; ".join(decision.reasons)
        elif self.environment == "SIMULATION" and order_type is OrderType.LIMIT and not self._limit_marketable(order, quote.bid, quote.ask):
            order.status = OrderStatus.ACCEPTED
        else:
            order.status = OrderStatus.APPROVED
            if self.environment == "SIMULATION":
                self.broker.execute(order, price)  # type: ignore[attr-defined]
            else:
                if self.selection_guard is not None and not self.selection_guard(user_id, self.environment):
                    raise ValueError("Trading environment changed before order submission")
                # Commit the uncertain intent before crossing the broker boundary.
                # A timeout may mean Alpaca accepted the order, so recovery only
                # queries its stable client ID and never resends automatically.
                try:
                    self.repository.save_intent(user_id, order, account)
                except IntegrityError as exc:
                    # Another process may have committed the same caller key.
                    # Only its committed intent may cross the broker boundary.
                    existing = self.repository.find_by_idempotency(user_id, idempotency_key)
                    if existing is None:
                        raise
                    if (existing.symbol, existing.side, existing.quantity, existing.order_type, existing.limit_price) != (
                        order.symbol, order.side, order.quantity, order.order_type, order.limit_price
                    ):
                        raise ValueError("Idempotency key was already used for a different order") from exc
                    approved = existing.status is not OrderStatus.RISK_REJECTED
                    reasons = () if approved or existing.rejection_reason is None else (existing.rejection_reason,)
                    return existing, RiskDecision(approved, reasons, self._order_value(existing)), True
                if self.selection_guard is not None and not self.selection_guard(user_id, self.environment):
                    order.status = OrderStatus.REJECTED
                    self.repository.record_submission(user_id, order)
                    raise ValueError("Trading environment changed before broker submission")
                try:
                    order.broker_order_id = self.broker.submit(order, idempotency_key=idempotency_key)
                except Exception:
                    order.status = OrderStatus.UNKNOWN
                    await self.publish({"type": "order.updated", "user_id": user_id, "order_id": order.id, "status": OrderStatus.UNKNOWN.value})
                    return order, decision, False
                order.status = OrderStatus.SUBMITTED
                self.repository.record_submission(user_id, order)
                await self.publish({"type": "order.updated", "user_id": user_id, "order_id": order.id, "status": order.status.value})
                return order, decision, False
        self.repository.save(user_id, order, account, "order.updated", risk_approved=decision.approved, risk_reasons=decision.reasons)
        await self.publish({"type": "order.updated", "user_id": user_id, "order_id": order.id, "status": order.status.value})
        return order, decision, False

    async def cancel_order(self, order_id: str, user_id: str) -> Order:
        """Cancel a local resting order or request broker cancellation.

        Args:
            order_id: Order belonging to the authenticated user.
            user_id: Authenticated account owner.

        Returns:
            Current order; broker cancellation is pending until reconciliation.
        """
        order = self.repository.get_order(user_id, order_id)
        if order is None:
            raise KeyError(order_id)
        if self.environment in {"PAPER", "LIVE"} and order.status in {OrderStatus.SUBMITTED, OrderStatus.UNKNOWN}:
            if not order.broker_order_id:
                raise ValueError("Broker order outcome is unknown; reconcile before canceling")
            bound_id = self.repository.bound_broker_account(user_id)
            if not bound_id or self.broker.account_id() != bound_id:  # type: ignore[attr-defined]
                raise ValueError("Broker account binding changed; cancellation is unavailable")
            try:
                self.broker.cancel(order.broker_order_id)
            except Exception as exc:
                raise ValueError("Broker cancellation is unavailable; reconcile order status") from exc
            await self.publish({"type": "order.cancel_requested", "user_id": user_id, "order_id": order.id})
            return order
        if order.status is not OrderStatus.ACCEPTED:
            raise ValueError(f"Order in {order.status} state cannot be canceled")
        order.status = OrderStatus.CANCELED
        account, _ = self.repository.load_account(user_id)
        self.repository.save(user_id, order, account, "order.canceled")
        await self.publish({"type": "order.updated", "user_id": user_id, "order_id": order.id, "status": order.status.value})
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
        if self.environment in {"PAPER", "LIVE"} and hasattr(self.broker, "account"):
            bound_id = self.repository.bound_broker_account(user_id)
            if not bound_id or self.broker.account_id() != bound_id:  # type: ignore[attr-defined]
                raise ValueError("Broker account binding changed; trading is unavailable")
            return self.broker.account()  # type: ignore[attr-defined]
        return self.repository.load_account(user_id)[0]

    def quote(self, symbol: str):
        """Read a quote appropriate to this service's execution environment.

        Args:
            symbol: Stock symbol.

        Returns:
            Fresh provider quote for connected modes or simulation quote.
        """
        if self.environment in {"PAPER", "LIVE"}:
            return self.broker.quote(symbol)  # type: ignore[attr-defined]
        return self.market_data.get_quote(symbol)

    def valuation_quote(self, symbol: str):
        """Read a provider price suitable for portfolio display.

        Args:
            symbol: Stock symbol.

        Returns:
            Latest provider trade for connected modes or simulation quote.
        """
        if self.environment in {"PAPER", "LIVE"}:
            return self.broker.valuation_quote(symbol)  # type: ignore[attr-defined]
        return self.market_data.get_quote(symbol)

    def orders(self, user_id: str) -> list[Order]:
        return self.repository.list_orders(user_id)

    def paper_order_history(self) -> list[dict[str, str | None]]:
        """Read orders from the configured Alpaca paper account.

        Returns:
            The broker's account-wide order history.
        """
        if self.environment not in {"PAPER", "LIVE"} or not hasattr(self.broker, "order_history"):
            raise RuntimeError("Alpaca order history is unavailable in simulation")
        return self.broker.order_history()  # type: ignore[attr-defined]

    def set_kill_switch(self, user_id: str, active: bool) -> None:
        self.repository.set_kill_switch(user_id, active)

    def reconcile(self, user_id: str) -> None:
        """Recover one user's uncertain submissions and new broker fills.

        Args:
            user_id: Bound broker account owner.
        """
        bound_id = self.repository.bound_broker_account(user_id)
        if not bound_id or self.broker.account_id() != bound_id:  # type: ignore[attr-defined]
            raise ValueError("Broker account binding changed; reconciliation is unavailable")
        for _, order in self.repository.pending_orders(user_id):
            if not order.broker_order_id:
                found = self.broker.lookup_by_client_order_id(order.client_order_id)  # type: ignore[attr-defined]
                if found is None:
                    continue
                order.broker_order_id, state = found
                order.status = OrderStatus.SUBMITTED
                self.repository.record_submission(user_id, order)
            else:
                state = self.broker.status(order.broker_order_id)
            if state.price is not None and state.quantity > order.filled_quantity:
                self.repository.apply_fill(user_id, order, state.quantity, state.price, state.execution_id)
                reloaded = self.repository.get_order(user_id, order.id)
                if reloaded is None:
                    raise RuntimeError("Reconciled order is unavailable")
                order = reloaded
            if state.status in (OrderStatus.CANCELED, OrderStatus.REJECTED):
                order.status = state.status
                self.repository.save(user_id, order, self.repository.load_account(user_id)[0], "order.reconciled")
