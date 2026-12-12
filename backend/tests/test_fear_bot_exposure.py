"""Fill-derived ownership checks for the automated fear-rebound bot."""

from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.database import create_database_engine, create_session_factory, initialize_database
from app.models import AccountRecord, BotRecord, OrderRecord, UserRecord
from app.repositories.trading import TradingRepository
from app.services.trading_environment import EnvironmentUnavailable, TradingEnvironmentService


def test_bot_exposure_uses_only_own_fills_in_selected_environment(tmp_path: Path) -> None:
    """Manual, other-bot, and other-environment orders cannot grant sell rights.

    Args:
        tmp_path: Temporary database location.

    Returns:
        None.
    """
    engine = create_database_engine(f"sqlite:///{(tmp_path / 'fear_bot.db').as_posix()}")
    initialize_database(engine)
    factory = create_session_factory(engine)
    with factory.begin() as session:
        session.add(UserRecord(id="owner", email="owner@example.com", password_hash="test", role="TRADER"))
        session.flush()
        session.add_all([
            AccountRecord(id="sim-account", user_id="owner", environment="SIMULATION"),
            AccountRecord(id="paper-account", user_id="owner", environment="PAPER"),
        ])
        session.flush()
        for order_id, account_id, key, side, filled in (
            ("own-buy", "sim-account", "bot:fear:entry:1", "BUY", "2.5"),
            ("own-sell", "sim-account", "bot:fear:exit:1", "SELL", "0.5"),
            ("manual-buy", "sim-account", "manual:entry", "BUY", "20"),
            ("other-bot-buy", "sim-account", "bot:other:entry:1", "BUY", "30"),
            ("paper-buy", "paper-account", "bot:fear:entry:1", "BUY", "40"),
        ):
            session.add(OrderRecord(
                id=order_id,
                account_id=account_id,
                client_order_id=f"qe-{order_id}",
                idempotency_key=key,
                symbol="AAPL",
                side=side,
                quantity=Decimal(filled),
                order_type="MARKET",
                status="FILLED",
                filled_quantity=Decimal(filled),
                filled_average_price=Decimal("10"),
            ))
    simulation = TradingRepository(factory, "SIMULATION")
    paper = TradingRepository(factory, "PAPER")
    assert simulation.bot_exposure("owner", "fear") == (Decimal("2.0"), False)
    assert paper.bot_exposure("owner", "fear") == (Decimal("40"), False)
    assert simulation.bot_exposure("owner", "other") == (Decimal("30"), False)
    engine.dispose()


def test_pending_bot_order_blocks_a_second_signal(tmp_path: Path) -> None:
    """An unresolved own order prevents duplicate entry or exit attempts.

    Args:
        tmp_path: Temporary database location.

    Returns:
        None.
    """
    engine = create_database_engine(f"sqlite:///{(tmp_path / 'pending_bot.db').as_posix()}")
    initialize_database(engine)
    factory = create_session_factory(engine)
    with factory.begin() as session:
        session.add(UserRecord(id="owner", email="owner@example.com", password_hash="test", role="TRADER"))
        session.flush()
        session.add(AccountRecord(id="paper-account", user_id="owner", environment="PAPER"))
        session.flush()
        session.add(OrderRecord(
            id="pending-buy", account_id="paper-account", client_order_id="qe-pending-buy",
            idempotency_key="bot:fear:entry:1", symbol="AAPL", side="BUY",
            quantity=Decimal("3"), order_type="MARKET", status="UNKNOWN",
            filled_quantity=Decimal("1"), filled_average_price=Decimal("10"),
        ))
    paper = TradingRepository(factory, "PAPER")
    assert paper.bot_exposure("owner", "fear") == (Decimal("1"), True)
    engine.dispose()


@pytest.mark.parametrize("order_status,filled", [("FILLED", "1"), ("UNKNOWN", "0")])
def test_bot_with_owned_or_pending_order_cannot_be_stopped_or_deleted(
    tmp_path: Path, order_status: str, filled: str,
) -> None:
    """Stop and delete preserve responsibility for any open bot exposure.

    Args:
        tmp_path: Temporary database location.
        order_status: Filled or unresolved order status.
        filled: Shares already filled by the broker.

    Returns:
        None.
    """
    engine = create_database_engine(f"sqlite:///{(tmp_path / 'open_bot.db').as_posix()}")
    initialize_database(engine)
    factory = create_session_factory(engine)
    with factory.begin() as session:
        session.add(UserRecord(id="owner", email="owner@example.com", password_hash="test", role="TRADER", selected_environment="PAPER"))
        session.flush()
        session.add_all([
            AccountRecord(id="paper-account", user_id="owner", environment="PAPER"),
            BotRecord(id="fear", user_id="owner", name="Fear", strategy_id="fear-rebound", symbol="AAPL",
                      parameters_json='{"bot_type":"DAY_TRADING","quantity":"1"}', environment="PAPER", status="RUNNING"),
        ])
        session.flush()
        session.add(OrderRecord(
            id="bot-entry", account_id="paper-account", client_order_id="qe-bot-entry",
            idempotency_key="bot:fear:20261210:entry", symbol="AAPL", side="BUY",
            quantity=Decimal("1"), order_type="MARKET", status=order_status,
            filled_quantity=Decimal(filled), filled_average_price=Decimal("10") if filled != "0" else None,
        ))
    paper = TradingRepository(factory, "PAPER")
    with pytest.raises(ValueError, match="filled position|pending orders"):
        paper.set_bot_status("owner", "fear", "STOPPED")
    with pytest.raises(ValueError, match="filled position|pending orders"):
        paper.delete_bot("owner", "fear")
    environments = TradingEnvironmentService(
        factory, SimpleNamespace(get=lambda *_args: None), live_enabled=False, requested_mode="simulation",
    )
    with pytest.raises(EnvironmentUnavailable, match="Close the fear rebound bot position"):
        environments.select("owner", "SIMULATION")
    engine.dispose()
