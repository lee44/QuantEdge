"""Deterministic connected order boundary and recovery checks."""

import asyncio
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

from app.brokers.base import BrokerOrderStatus
from app.database import create_database_engine, create_session_factory, initialize_database
from app.domain import Account, OrderStatus, OrderType, Quote, Side
from app.market_data.simulation import SimulatedMarketData
from app.models import UserRecord
from app.repositories.trading import TradingRepository
from app.risk.service import RiskService
from app.services.trading import TradingService


class DeterministicConnectedBroker:
    """In memory broker with an uncertain first submission."""

    environment = "PAPER"

    def __init__(self, account_id: str) -> None:
        """Initialize one isolated broker account.

        Args:
            account_id: Unique broker account identifier.
        """
        self.id = account_id
        self.submit_calls = 0
        self.client_order_id: str | None = None
        self.found = False

    def account_id(self) -> str:
        """Return the broker account ID.

        Returns:
            Broker account ID.
        """
        return self.id

    def account(self) -> Account:
        """Return a fixed account before fills.

        Returns:
            Broker account snapshot.
        """
        return Account()

    def open_order_count(self) -> int:
        """Return no externally pending orders.

        Returns:
            Number of open broker orders.
        """
        return 0

    def buying_power(self) -> Decimal:
        """Return deterministic broker buying power.

        Returns:
            Available funds.
        """
        return Decimal("100000")

    def quote(self, symbol: str) -> Quote:
        """Return a fresh deterministic provider quote.

        Args:
            symbol: Requested stock symbol.

        Returns:
            Price used by risk checks.
        """
        return Quote(symbol, Decimal("9.99"), Decimal("10"), Decimal("10"), datetime.now(UTC), "ALPACA_IEX")

    def submit(self, order, *, idempotency_key: str) -> str:  # type: ignore[no-untyped-def]
        """Simulate an accepted broker order whose response was lost.

        Args:
            order: Submitted domain order.
            idempotency_key: Request idempotency key.

        Returns:
            Broker order ID if a response is ever delivered.
        """
        self.submit_calls += 1
        self.client_order_id = order.client_order_id
        raise TimeoutError("response lost")

    def lookup_by_client_order_id(self, client_order_id: str):  # type: ignore[no-untyped-def]
        """Find the accepted order by stable client ID after timeout.

        Args:
            client_order_id: Persisted client order ID.

        Returns:
            Broker ID and state if reconciliation can see it.
        """
        assert client_order_id == self.client_order_id
        if not self.found:
            return None
        return "broker-order-1", BrokerOrderStatus(OrderStatus.SUBMITTED, Decimal("0"), None)

    def status(self, broker_order_id: str) -> BrokerOrderStatus:
        """Return an unfilled submitted order.

        Args:
            broker_order_id: Broker order identifier.

        Returns:
            Order state.
        """
        assert broker_order_id == "broker-order-1"
        return BrokerOrderStatus(OrderStatus.SUBMITTED, Decimal("0"), None)


def test_uncertain_submission_is_persisted_and_never_resent(tmp_path: Path) -> None:
    """A response timeout cannot trigger a duplicate broker submission.

    Args:
        tmp_path: Temporary database directory.
    """
    engine = create_database_engine(f"sqlite:///{tmp_path / 'uncertain.db'}")
    initialize_database(engine)
    factory = create_session_factory(engine)
    with factory.begin() as session:
        user = UserRecord(email="owner@example.com", password_hash="test")
        session.add(user)
        session.flush()
        user_id = user.id
    repository = TradingRepository(factory, "PAPER")
    broker = DeterministicConnectedBroker("paper-account")
    repository.bind_broker_account(user_id, broker.account_id(), broker.account())

    async def publish(_event: dict[str, object]) -> None:
        """Accept emitted order events without external transport.

        Args:
            _event: Emitted event payload.
        """

    service = TradingService(
        SimulatedMarketData(), broker,
        RiskService(max_order_notional=Decimal("25000"), max_position_percent=Decimal("25"), max_order_quantity=Decimal("10000")),
        repository, publish, environment="PAPER",
    )

    async def exercise() -> None:
        """Submit twice, then recover from a broker lookup."""
        payload = dict(symbol="AAPL", side=Side.BUY, quantity=Decimal("1"), order_type=OrderType.MARKET,
                       idempotency_key="uncertain-0001", user_id=user_id)
        first, decision, duplicate = await service.submit_order(**payload)
        assert decision.approved and not duplicate
        assert first.status is OrderStatus.UNKNOWN
        retry, _decision, duplicate = await service.submit_order(**payload)
        assert duplicate and retry.id == first.id
        assert broker.submit_calls == 1
        assert retry.client_order_id == broker.client_order_id
        assert retry.broker_order_id is None
        broker.found = True
        service.reconcile(user_id)
        recovered = repository.get_order(user_id, first.id)
        assert recovered is not None
        assert recovered.broker_order_id == "broker-order-1"
        assert broker.submit_calls == 1

    try:
        asyncio.run(exercise())
    finally:
        engine.dispose()


def test_connected_buy_limit_uses_limit_price_for_risk(tmp_path: Path) -> None:
    """A limit above the quote cannot evade the order notional ceiling.

    Args:
        tmp_path: Temporary database directory.
    """
    engine = create_database_engine(f"sqlite:///{tmp_path / 'limit.db'}")
    initialize_database(engine)
    factory = create_session_factory(engine)
    with factory.begin() as session:
        user = UserRecord(email="owner@example.com", password_hash="test")
        session.add(user)
        session.flush()
        user_id = user.id
    broker = DeterministicConnectedBroker("paper-account")
    repository = TradingRepository(factory, "PAPER")
    repository.bind_broker_account(user_id, broker.account_id(), broker.account())

    async def publish(_event: dict[str, object]) -> None:
        """Discard local test events.

        Args:
            _event: Emitted event payload.
        """

    service = TradingService(
        SimulatedMarketData(), broker,
        RiskService(max_order_notional=Decimal("50"), max_position_percent=Decimal("25"), max_order_quantity=Decimal("10000")),
        repository, publish, environment="PAPER",
    )

    async def exercise() -> None:
        """Submit a high limit and inspect the risk decision."""
        order, decision, _duplicate = await service.submit_order(
            symbol="AAPL", side=Side.BUY, quantity=Decimal("1"), order_type=OrderType.LIMIT,
            limit_price=Decimal("100"), idempotency_key="limit-risk-0001", user_id=user_id,
        )
        assert not decision.approved
        assert order.status is OrderStatus.RISK_REJECTED
        assert broker.submit_calls == 0

    try:
        asyncio.run(exercise())
    finally:
        engine.dispose()
