"""Automated fear bot order boundaries with deterministic provider stand-ins."""

import asyncio
import json
from datetime import UTC, datetime
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.domain import Side
from workers import tasks


def _bot() -> SimpleNamespace:
    """Build one configured day bot.

    Returns:
        Bot record stand-in.
    """
    return SimpleNamespace(
        id="fear-bot", user_id="owner", symbol="AAPL", strategy_id="fear-rebound",
        parameters_json=json.dumps({"bot_type": "DAY_TRADING", "quantity": "5"}),
    )


def _trading(owned: Decimal, pending: bool, environment: str = "SIMULATION") -> tuple[SimpleNamespace, list[str]]:
    """Build a service stand-in whose repository reports fill-derived exposure.

    Args:
        owned: Bot-owned filled shares.
        pending: Whether a bot order is unresolved.
        environment: Active trading environment.

    Returns:
        Trading service stand-in and recorded heartbeat states.
    """
    states: list[str] = []
    repository = SimpleNamespace(
        bot_exposure=lambda _user, _bot: (owned, pending),
        update_bot_heartbeat=lambda _bot, state, *_args: states.append(state),
        renew_bot_claim=lambda *_args: True,
        last_bot_buy_at=lambda *_args: None,
        record_bot_activity=lambda *_args: None,
    )
    trading = SimpleNamespace(
        environment=environment, repository=repository,
        submit_order=AsyncMock(return_value=(None, SimpleNamespace(approved=True), False)),
    )
    return trading, states


def test_owned_exit_uses_filled_quantity_without_news_or_model(monkeypatch: pytest.MonkeyPatch) -> None:
    """The exit sells only this bot's fills and does not wait for news scoring.

    Args:
        monkeypatch: Test-scoped clock and model replacements.

    Returns:
        None.
    """
    now = datetime(2026, 12, 10, 20, 47, tzinfo=UTC)
    monkeypatch.setattr(tasks, "datetime", SimpleNamespace(now=lambda _tz: now))
    scorer = AsyncMock(side_effect=AssertionError("exit must not request news"))
    monkeypatch.setattr(tasks, "assess_fear_news", scorer)
    trading, states = _trading(Decimal("1.25"), False)
    asyncio.run(tasks._evaluate_fear_bot(trading, _bot(), Decimal("5"), "lease", None, None, None))
    trading.submit_order.assert_awaited_once()
    kwargs = trading.submit_order.await_args.kwargs
    assert kwargs["side"] is Side.SELL
    assert kwargs["quantity"] == Decimal("1.25")
    assert kwargs["idempotency_key"] == "bot:fear-bot:20261210:exit"
    assert states == ["EXIT_SUBMITTED"]
    scorer.assert_not_awaited()


def test_pending_order_blocks_further_entry_or_exit(monkeypatch: pytest.MonkeyPatch) -> None:
    """A partially filled unresolved order blocks another broker request.

    Args:
        monkeypatch: Test-scoped clock replacement.

    Returns:
        None.
    """
    now = datetime(2026, 12, 10, 20, 47, tzinfo=UTC)
    monkeypatch.setattr(tasks, "datetime", SimpleNamespace(now=lambda _tz: now))
    trading, states = _trading(Decimal("1.25"), True)
    asyncio.run(tasks._evaluate_fear_bot(trading, _bot(), Decimal("5"), "lease", None, None, None))
    trading.submit_order.assert_not_awaited()
    assert states == ["WAITING_ORDER"]


def test_one_completed_entry_blocks_another_same_session(monkeypatch: pytest.MonkeyPatch) -> None:
    """A prior accepted entry prevents repeat LLM work and another buy.

    Args:
        monkeypatch: Test-scoped clock and model replacements.

    Returns:
        None.
    """
    now = datetime(2026, 12, 10, 16, 1, tzinfo=UTC)
    monkeypatch.setattr(tasks, "datetime", SimpleNamespace(now=lambda _tz: now))
    scorer = AsyncMock(side_effect=AssertionError("repeat entry must not request news"))
    monkeypatch.setattr(tasks, "assess_fear_news", scorer)
    trading, states = _trading(Decimal("0"), False)
    trading.repository.last_bot_buy_at = lambda *_args: now
    asyncio.run(tasks._evaluate_fear_bot(trading, _bot(), Decimal("5"), "lease", None, None, None))
    trading.submit_order.assert_not_awaited()
    scorer.assert_not_awaited()
    assert states == ["WAITING_NEXT_SESSION"]


def test_live_environment_fails_before_any_data_or_order() -> None:
    """Persisted live bot records cannot execute this strategy.

    Returns:
        None.
    """
    trading, states = _trading(Decimal("0"), False, "LIVE")
    with pytest.raises(ValueError, match="cannot trade live"):
        asyncio.run(tasks._evaluate_fear_bot(trading, _bot(), Decimal("5"), "lease", None, None, None))
    trading.submit_order.assert_not_awaited()
    assert not states


def test_overdue_exit_does_not_submit_after_market_window(monkeypatch: pytest.MonkeyPatch) -> None:
    """The worker records stranded filled shares after its allowed exit window.

    Args:
        monkeypatch: Test-scoped clock replacement.

    Returns:
        None.
    """
    now = datetime(2026, 12, 10, 21, 2, tzinfo=UTC)
    monkeypatch.setattr(tasks, "datetime", SimpleNamespace(now=lambda _tz: now))
    trading, states = _trading(Decimal("1.25"), False)
    asyncio.run(tasks._evaluate_fear_bot(trading, _bot(), Decimal("5"), "lease", None, None, None))
    trading.submit_order.assert_not_awaited()
    assert states == ["EXIT_OVERDUE"]
