"""Worker enforcement for buy-only bots."""

import asyncio
import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from app.domain import Bar, Side
from app.strategies.contracts import OrderProposal
from workers.tasks import evaluate_persisted_bots, frequency_allows_buy


def test_long_term_worker_rejects_sell_proposal() -> None:
    """A bad strategy proposal must never reach paper order submission."""
    bot = SimpleNamespace(id="bot-1", user_id="user-1", symbol="AAPL", strategy_id="long-dip-buy", parameters_json=json.dumps({"bot_type": "LONG_TERM", "drop_percent": "2", "quantity": "1"}))
    repository = SimpleNamespace(list_running_bots=lambda: [bot], update_bot_heartbeat=lambda *_args: None)
    start = datetime(2026, 1, 1, tzinfo=UTC)
    bars = [Bar("AAPL", start + timedelta(days=day), Decimal("10"), Decimal("10"), Decimal("10"), Decimal("10"), 100) for day in range(4)]
    trading = SimpleNamespace(repository=repository, market_data=SimpleNamespace(get_bars=lambda *_args: bars), submit_order=AsyncMock())
    proposal = OrderProposal("AAPL", Side.SELL, Decimal("1"), "invalid sell", "long-dip-buy")
    with patch("workers.tasks.LongTermDipBuy.evaluate", return_value=proposal):
        asyncio.run(evaluate_persisted_bots(trading))
    trading.submit_order.assert_not_awaited()


def test_buy_interval_uses_days_weeks_and_calendar_months() -> None:
    """The configured interval is measured from the previous accepted buy."""
    bought = datetime(2026, 1, 31, 15, tzinfo=UTC)
    assert not frequency_allows_buy(bought, 2, "hours", bought + timedelta(hours=1))
    assert frequency_allows_buy(bought, 2, "hours", bought + timedelta(hours=2))
    assert not frequency_allows_buy(bought, 1, "days", bought + timedelta(hours=23))
    assert frequency_allows_buy(bought, 1, "days", bought + timedelta(days=1))
    assert not frequency_allows_buy(bought, 2, "weeks", bought + timedelta(days=13))
    assert frequency_allows_buy(bought, 2, "weeks", bought + timedelta(days=14))
    assert not frequency_allows_buy(bought, 1, "months", datetime(2026, 2, 28, 14, tzinfo=UTC))
    assert frequency_allows_buy(bought, 1, "months", datetime(2026, 2, 28, 15, tzinfo=UTC))


def test_long_term_worker_waits_when_frequency_not_due() -> None:
    """A fresh entry signal cannot submit another buy too soon."""
    bot = SimpleNamespace(id="bot-1", user_id="user-1", symbol="AAPL", strategy_id="long-dip-buy", parameters_json=json.dumps({"bot_type": "LONG_TERM", "drop_percent": "2", "quantity": "1", "frequency_count": 2, "frequency_unit": "weeks"}))
    states: list[str] = []
    repository = SimpleNamespace(list_running_bots=lambda: [bot], last_bot_buy_at=lambda *_args: datetime.now(UTC) - timedelta(days=1), update_bot_heartbeat=lambda _id, state, *_args: states.append(state))
    start = datetime(2026, 1, 1, tzinfo=UTC)
    bars = [Bar("AAPL", start + timedelta(days=day), Decimal("10"), Decimal("10"), Decimal("10"), Decimal("10"), 100) for day in range(4)]
    trading = SimpleNamespace(repository=repository, market_data=SimpleNamespace(get_bars=lambda *_args: bars), submit_order=AsyncMock())
    proposal = OrderProposal("AAPL", Side.BUY, Decimal("1"), "entry", "long-dip-buy")
    with patch("workers.tasks.LongTermDipBuy.evaluate", return_value=proposal):
        asyncio.run(evaluate_persisted_bots(trading))
    trading.submit_order.assert_not_awaited()
    assert states == ["WAITING_FREQUENCY"]
