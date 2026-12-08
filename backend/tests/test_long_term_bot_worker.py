"""Worker enforcement for buy-only bots."""

import asyncio
import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from app.domain import Bar, Side
from app.strategies.contracts import OrderProposal, StrategyContext
from app.strategies.long_term import ScheduledInvesting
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


def test_scheduled_investing_sizes_whole_shares_from_ask() -> None:
    """A cash budget buys only whole shares that fit the current ask."""
    strategy = ScheduledInvesting(Decimal("250"), Decimal("82.51"))
    proposal = strategy.evaluate(StrategyContext("AAPL", ()))
    assert proposal is not None
    assert proposal.quantity == Decimal("3")
    assert strategy.evaluate(StrategyContext("AAPL", ())).side is Side.BUY
    assert ScheduledInvesting(Decimal("80"), Decimal("82.51")).evaluate(StrategyContext("AAPL", ())) is None


def test_scheduled_worker_submits_risk_gated_buy_when_due() -> None:
    """The scheduled bot sends a sized buy through the existing trading service."""
    bot = SimpleNamespace(id="bot-1", user_id="user-1", symbol="AAPL", strategy_id="scheduled-investing", parameters_json=json.dumps({"bot_type": "LONG_TERM", "quantity": "1", "investment_amount": "250", "frequency_count": 1, "frequency_unit": "weeks"}))
    states: list[str] = []
    repository = SimpleNamespace(list_running_bots=lambda: [bot], last_bot_buy_at=lambda *_args: None, update_bot_heartbeat=lambda _id, state, *_args: states.append(state), update_bot_parameters=lambda *_args: None)
    now = datetime.now(UTC)
    bars = [Bar("AAPL", now - timedelta(days=1), Decimal("80"), Decimal("80"), Decimal("80"), Decimal("80"), 100)]
    market_data = SimpleNamespace(get_quote=lambda *_args: SimpleNamespace(ask=Decimal("82.51")), get_bars=lambda *_args: bars)
    result = SimpleNamespace(approved=True)
    trading = SimpleNamespace(repository=repository, market_data=market_data, submit_order=AsyncMock(return_value=(None, result, False)))
    asyncio.run(evaluate_persisted_bots(trading))
    trading.submit_order.assert_awaited_once()
    assert trading.submit_order.call_args.kwargs["quantity"] == Decimal("3")
    assert trading.submit_order.call_args.kwargs["side"] is Side.BUY
    assert states == ["PROPOSED"]


def test_scheduled_worker_waits_when_budget_cannot_buy_one_share() -> None:
    """An unaffordable share produces no order and a clear worker state."""
    bot = SimpleNamespace(id="bot-1", user_id="user-1", symbol="AAPL", strategy_id="scheduled-investing", parameters_json=json.dumps({"bot_type": "LONG_TERM", "quantity": "1", "investment_amount": "80", "frequency_count": 1, "frequency_unit": "weeks"}))
    states: list[str] = []
    repository = SimpleNamespace(list_running_bots=lambda: [bot], last_bot_buy_at=lambda *_args: None, update_bot_heartbeat=lambda _id, state, *_args: states.append(state))
    now = datetime.now(UTC)
    bars = [Bar("AAPL", now - timedelta(days=1), Decimal("80"), Decimal("80"), Decimal("80"), Decimal("80"), 100)]
    market_data = SimpleNamespace(get_quote=lambda *_args: SimpleNamespace(ask=Decimal("82.51")), get_bars=lambda *_args: bars)
    trading = SimpleNamespace(repository=repository, market_data=market_data, submit_order=AsyncMock())
    asyncio.run(evaluate_persisted_bots(trading))
    trading.submit_order.assert_not_awaited()
    assert states == ["WAITING_PRICE"]


def test_scheduled_worker_checks_interval_before_market_data() -> None:
    """An interval that is not due avoids quote reads and order submission."""
    bot = SimpleNamespace(id="bot-1", user_id="user-1", symbol="AAPL", strategy_id="scheduled-investing", parameters_json=json.dumps({"bot_type": "LONG_TERM", "quantity": "1", "investment_amount": "250", "frequency_count": 1, "frequency_unit": "weeks"}))
    states: list[str] = []
    repository = SimpleNamespace(list_running_bots=lambda: [bot], last_bot_buy_at=lambda *_args: datetime.now(UTC), update_bot_heartbeat=lambda _id, state, *_args: states.append(state))
    quote_reader = Mock()
    market_data = SimpleNamespace(get_quote=quote_reader)
    trading = SimpleNamespace(repository=repository, market_data=market_data, submit_order=AsyncMock())
    asyncio.run(evaluate_persisted_bots(trading))
    trading.submit_order.assert_not_awaited()
    quote_reader.assert_not_called()
    assert states == ["WAITING_FREQUENCY"]
