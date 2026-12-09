"""Deterministic persistence checks for user-owned connected orders."""

from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.database import create_database_engine, create_session_factory, initialize_database
from app.domain import Account, Order, OrderStatus, OrderType, Side
from app.models import CashFlowRecord, ExecutionRecord, UserRecord
from app.repositories.trading import TradingRepository


@pytest.fixture
def connected_repositories(tmp_path: Path):  # type: ignore[no-untyped-def]
    """Create isolated user and environment ledgers.

    Args:
        tmp_path: Temporary database directory.

    Yields:
        Session factory and two persisted user IDs.
    """
    engine = create_database_engine(f"sqlite:///{tmp_path / 'connected.db'}")
    initialize_database(engine)
    factory = create_session_factory(engine)
    with factory.begin() as session:
        first = UserRecord(email="first@example.com", password_hash="test")
        second = UserRecord(email="second@example.com", password_hash="test")
        session.add_all((first, second))
        session.flush()
        ids = first.id, second.id
    try:
        yield factory, *ids
    finally:
        engine.dispose()


def test_broker_account_binding_is_unique_per_environment_and_user(connected_repositories) -> None:  # type: ignore[no-untyped-def]
    """Two users cannot bind the same broker account in one environment.

    Args:
        connected_repositories: Isolated database fixture.
    """
    factory, first, second = connected_repositories
    paper = TradingRepository(factory, "PAPER")
    paper.bind_broker_account(first, "broker-1", Account())
    assert paper.bound_broker_account(first) == "broker-1"
    with pytest.raises((ValueError, IntegrityError)):
        paper.bind_broker_account(second, "broker-1", Account())
    assert paper.bound_broker_account(second) is None
    live = TradingRepository(factory, "LIVE")
    live.bind_broker_account(second, "broker-1", Account())
    assert live.bound_broker_account(second) == "broker-1"


def test_intent_survives_restart_without_broker_id(connected_repositories) -> None:  # type: ignore[no-untyped-def]
    """An uncertain submission remains recoverable under its original user and mode.

    Args:
        connected_repositories: Isolated database fixture.
    """
    factory, first, second = connected_repositories
    paper = TradingRepository(factory, "PAPER")
    paper.bind_broker_account(first, "paper-account", Account())
    order = Order("AAPL", Side.BUY, Decimal("2"), OrderType.MARKET, "intent-0001")
    paper.save_intent(first, order, Account())

    restarted = TradingRepository(factory, "PAPER")
    recovered = restarted.find_by_idempotency(first, "intent-0001")
    assert recovered is not None
    assert recovered.status is OrderStatus.UNKNOWN
    assert recovered.client_order_id == order.client_order_id
    assert recovered.broker_order_id is None
    assert any(user_id == first and pending.id == order.id for user_id, pending in restarted.pending_orders())
    assert restarted.find_by_idempotency(second, "intent-0001") is None
    assert TradingRepository(factory, "SIMULATION").find_by_idempotency(first, "intent-0001") is None


def test_cumulative_partial_fills_apply_only_new_quantity(connected_repositories) -> None:  # type: ignore[no-untyped-def]
    """Repeated broker polls cannot debit cash or add positions twice.

    Args:
        connected_repositories: Isolated database fixture.
    """
    factory, first, _second = connected_repositories
    paper = TradingRepository(factory, "PAPER")
    paper.bind_broker_account(first, "paper-account", Account())
    order = Order("AAPL", Side.BUY, Decimal("3"), OrderType.MARKET, "fills-0001")
    paper.save_intent(first, order, Account())
    paper.apply_fill(first, order, Decimal("1"), Decimal("10"), "execution-1")
    paper.apply_fill(first, order, Decimal("1"), Decimal("10"), "execution-1")
    paper.apply_fill(first, order, Decimal("3"), Decimal("12"), "execution-2")
    paper.apply_fill(first, order, Decimal("3"), Decimal("12"), "execution-2")

    account, _ = paper.load_account(first)
    persisted = paper.find_by_idempotency(first, "fills-0001")
    assert account.positions["AAPL"].quantity == Decimal("3")
    assert account.cash == Decimal("99964")
    assert persisted is not None
    assert persisted.filled_quantity == Decimal("3")
    assert persisted.status is OrderStatus.FILLED
    with factory() as session:
        assert len(session.scalars(select(ExecutionRecord)).all()) == 2
        assert len(session.scalars(select(CashFlowRecord)).all()) == 2


def test_fill_regression_and_overfill_leave_ledger_unchanged(connected_repositories) -> None:  # type: ignore[no-untyped-def]
    """Invalid cumulative broker states must not corrupt cash or positions.

    Args:
        connected_repositories: Isolated database fixture.
    """
    factory, first, _second = connected_repositories
    paper = TradingRepository(factory, "PAPER")
    paper.bind_broker_account(first, "paper-account", Account())
    order = Order("AAPL", Side.BUY, Decimal("2"), OrderType.MARKET, "bounds-0001")
    paper.save_intent(first, order, Account())
    paper.apply_fill(first, order, Decimal("1"), Decimal("10"), "execution-1")
    with pytest.raises(ValueError):
        paper.apply_fill(first, order, Decimal("0.5"), Decimal("10"), "execution-regression")
    with pytest.raises(ValueError):
        paper.apply_fill(first, order, Decimal("3"), Decimal("10"), "execution-overfill")
    account, _ = paper.load_account(first)
    assert account.cash == Decimal("99990")
    assert account.positions["AAPL"].quantity == Decimal("1")
    with factory() as session:
        assert len(session.scalars(select(ExecutionRecord)).all()) == 1


def test_terminal_status_preserves_prior_partial_fill(connected_repositories) -> None:  # type: ignore[no-untyped-def]
    """Canceling an unfilled remainder must retain prior execution accounting.

    Args:
        connected_repositories: Isolated database fixture.
    """
    factory, first, _second = connected_repositories
    paper = TradingRepository(factory, "PAPER")
    paper.bind_broker_account(first, "paper-account", Account())
    order = Order("AAPL", Side.BUY, Decimal("3"), OrderType.MARKET, "cancel-0001")
    paper.save_intent(first, order, Account())
    paper.apply_fill(first, order, Decimal("1"), Decimal("10"), "execution-1")
    persisted = paper.get_order(first, order.id)
    assert persisted is not None
    persisted.status = OrderStatus.CANCELED
    account, _ = paper.load_account(first)
    paper.save(first, persisted, account, "order.reconciled")
    after = paper.get_order(first, order.id)
    assert after is not None
    assert after.status is OrderStatus.CANCELED
    assert after.filled_quantity == Decimal("1")
    assert paper.load_account(first)[0].cash == Decimal("99990")
    with factory() as session:
        assert len(session.scalars(select(ExecutionRecord)).all()) == 1
        assert len(session.scalars(select(CashFlowRecord)).all()) == 1
