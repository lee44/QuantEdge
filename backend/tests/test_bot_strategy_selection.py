"""Bot creation accepts only strategies supported by the worker."""

import pytest
from pydantic import ValidationError

from app.api.schemas import BotCreate


def test_bot_accepts_supported_moving_average_strategies() -> None:
    """Existing EMA and SMA day trading bots retain their behavior."""
    for strategy_id in ("ema-trend", "sma-crossover"):
        assert BotCreate(name="Trend", symbol="AAPL", strategy_id=strategy_id).strategy_id == strategy_id


def test_fear_rebound_is_day_trading_only() -> None:
    """News-driven automated orders stay inside the day trading bot type.

    Returns:
        None.
    """
    bot = BotCreate(name="Fear rebound", symbol="AAPL", bot_type="DAY_TRADING", strategy_id="fear-rebound")
    assert bot.strategy_id == "fear-rebound"
    with pytest.raises(ValidationError):
        BotCreate(name="Fear rebound", symbol="AAPL", bot_type="LONG_TERM", strategy_id="fear-rebound")


def test_bot_rejects_research_only_strategy() -> None:
    """A strategy without worker execution cannot be started as a bot."""
    with pytest.raises(ValidationError):
        BotCreate(name="Trend", symbol="AAPL", strategy_id="pairs-spread")


def test_long_term_strategy_requires_long_term_bot_type() -> None:
    """Persisted bot type and strategy must agree before execution."""
    assert BotCreate(name="Entry", symbol="AAPL", bot_type="LONG_TERM", strategy_id="long-dip-buy").bot_type == "LONG_TERM"
    with pytest.raises(ValidationError):
        BotCreate(name="Entry", symbol="AAPL", bot_type="LONG_TERM", strategy_id="ema-trend")
    with pytest.raises(ValidationError):
        BotCreate(name="Entry", symbol="AAPL", bot_type="DAY_TRADING", strategy_id="long-dip-buy")


def test_long_term_dip_parameters_are_validated() -> None:
    """Drop threshold and minimum purchase interval stay within supported bounds."""
    with pytest.raises(ValidationError):
        BotCreate(name="Entry", symbol="AAPL", bot_type="LONG_TERM", strategy_id="long-dip-buy", drop_percent=0)
    with pytest.raises(ValidationError):
        BotCreate(name="Entry", symbol="AAPL", bot_type="LONG_TERM", strategy_id="long-dip-buy", frequency_count=0)


def test_scheduled_investing_requires_valid_budget_and_interval() -> None:
    """Scheduled purchases accept positive cents and weekly or monthly timing."""
    bot = BotCreate(name="Invest", symbol="SPY", bot_type="LONG_TERM", strategy_id="scheduled-investing", investment_amount="250.00", frequency_unit="months")
    assert str(bot.investment_amount) == "250.00"
    for invalid in ("0", "-1", "10.001"):
        with pytest.raises(ValidationError):
            BotCreate(name="Invest", symbol="SPY", bot_type="LONG_TERM", strategy_id="scheduled-investing", investment_amount=invalid)
    with pytest.raises(ValidationError):
        BotCreate(name="Invest", symbol="SPY", bot_type="LONG_TERM", strategy_id="scheduled-investing", frequency_unit="days")
