"""Purchase frequency persists through the environment-specific order ledger."""

from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

from app.database import create_database_engine, create_session_factory, initialize_database
from app.domain import Order, OrderStatus, OrderType, Side
from app.models import UserRecord
from app.repositories.trading import TradingRepository


def test_last_bot_buy_is_persisted_and_environment_scoped(tmp_path: Path) -> None:
    """Only an accepted buy by this bot in this environment starts the interval."""
    engine = create_database_engine(f"sqlite:///{(tmp_path / 'bots.db').as_posix()}")
    initialize_database(engine)
    factory = create_session_factory(engine)
    with factory.begin() as session:
        session.add(UserRecord(id="user-1", email="bot@example.com", password_hash="test", role="TRADER"))
    paper = TradingRepository(factory, "PAPER")
    simulation = TradingRepository(factory, "SIMULATION")
    account, _ = paper.load_account("user-1")
    submitted_at = datetime(2026, 1, 31, 15, tzinfo=UTC)
    order = Order("AAPL", Side.BUY, Decimal("1"), OrderType.MARKET, "bot:bot-1:bar-1", created_at=submitted_at)
    order.status = OrderStatus.SUBMITTED
    paper.save("user-1", order, account, "order.updated")
    assert paper.last_bot_buy_at("user-1", "bot-1") == submitted_at
    assert paper.last_bot_buy_at("user-1", "bot-2") is None
    assert simulation.last_bot_buy_at("user-1", "bot-1") is None
    engine.dispose()
