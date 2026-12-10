from datetime import UTC, datetime, timedelta
from decimal import Decimal
from unittest.mock import patch

import pytest

from app.api.simulations import SimulationRequest, _execute_simulation, _optimization_values
from app.backtesting.engine import BacktestConfig, BacktestEngine
from app.backtesting.metrics import calculate_metrics
from app.backtesting.sweep import EmaParameters, ema_parameter_grid, run_ema_sweep, run_walk_forward_sweep
from app.backtesting.walk_forward import walk_forward
from app.api.simulations import serialize, serialize_parameters
from app.domain import Bar, Side
from app.strategies.contracts import OrderProposal, StrategyContext


def _bars(prices: list[int]) -> list[Bar]:
    """Build deterministic daily bars whose open and close equal each price.

    Args:
        prices: Ordered prices for the simulated bars.

    Returns:
        Simulated historical bars for one symbol.
    """
    start = datetime(2024, 1, 1, tzinfo=UTC)
    return [
        Bar("AAA", start + timedelta(days=index), Decimal(str(price)), Decimal(str(price)), Decimal(str(price)), Decimal(str(price)), 100)
        for index, price in enumerate(prices)
    ]


class _BuyThenSell:
    """Buy after the first completed bar and sell after the second."""

    def evaluate(self, context: StrategyContext) -> OrderProposal | None:
        """Return one deterministic round trip.

        Args:
            context: Completed bars available before the current fill bar.

        Returns:
            A buy, sell, or no order proposal.
        """
        if len(context.bars) == 1:
            return OrderProposal(context.symbol, Side.BUY, Decimal("1"), "test buy", "test")
        if len(context.bars) == 2:
            return OrderProposal(context.symbol, Side.SELL, Decimal("1"), "test sell", "test")
        return None


class _BuyAndHold:
    """Buy once and leave the position open for forced liquidation coverage."""

    def evaluate(self, context: StrategyContext) -> OrderProposal | None:
        """Return one buy proposal after the first completed bar.

        Args:
            context: Completed bars available before the current fill bar.

        Returns:
            A single buy proposal or no order.
        """
        if len(context.bars) == 1:
            return OrderProposal(context.symbol, Side.BUY, Decimal("1"), "test buy", "test")
        return None


class _NoOpStrategy:
    """Strategy used to isolate walk-forward window boundaries."""

    def evaluate(self, context: StrategyContext) -> OrderProposal | None:
        """Return no order for every bar.

        Args:
            context: Completed bars available before the current bar.

        Returns:
            No order proposal.
        """
        return None


def test_ema_grid_rejects_invalid_pairs_and_is_stable() -> None:
    assert [(item.fast_period, item.slow_period) for item in ema_parameter_grid([2, 2, 5], [3, 5, 1])] == [(2, 3), (2, 5)]
    with pytest.raises(ValueError):
        ema_parameter_grid([1], [1])


def test_sweep_returns_train_and_held_out_results() -> None:
    start = datetime(2024, 1, 1, tzinfo=UTC)
    bars = [Bar("AAA", start + timedelta(minutes=i), Decimal(str(10 + i)), Decimal(str(11 + i)), Decimal(str(9 + i)), Decimal(str(10 + i)), 100) for i in range(30)]
    results = run_ema_sweep({"AAA": bars}, ema_parameter_grid([2], [5]), test_fraction=Decimal("0.3"))
    assert [result.test for result in results] == [False, True]
    assert all(result.parameters.fast_period == 2 for result in results)


def test_simulation_serializer_handles_slotted_metrics() -> None:
    start = datetime(2024, 1, 1, tzinfo=UTC)
    bars = [Bar("AAA", start + timedelta(minutes=i), Decimal(str(10 + i)), Decimal(str(11 + i)), Decimal(str(9 + i)), Decimal(str(10 + i)), 100) for i in range(30)]
    result = run_ema_sweep({"AAA": bars}, ema_parameter_grid([2], [5]), test_fraction=Decimal("0.3"))[1]

    serialized = serialize(result)

    assert serialized["metrics"]["trade_count"] == str(result.backtest.metrics.trade_count)
    assert serialized["equity_curve"]


def test_simulation_serializer_exposes_full_activity_with_training_item() -> None:
    """Expose both validation partitions for the requested-period activity view."""
    start = datetime(2024, 1, 1, tzinfo=UTC)
    bars = [Bar("AAA", start + timedelta(minutes=i), Decimal(str(10 + i)), Decimal(str(11 + i)), Decimal(str(9 + i)), Decimal(str(10 + i)), 100) for i in range(30)]
    results = run_ema_sweep({"AAA": bars}, ema_parameter_grid([2], [5]), test_fraction=Decimal("0.3"))

    serialized = serialize(results[1], results[0])

    assert len(serialized["activity_trades"]) == len(results[0].backtest.trades) + len(results[1].backtest.trades)


def test_simulation_parameter_serializer_handles_decimal() -> None:
    parameters = ema_parameter_grid([2], [5])[0]

    assert serialize_parameters(parameters) == {"fast_period": 2, "slow_period": 5, "quantity": "1"}


def test_realized_win_rate_counts_profitable_round_trips_not_sell_fills() -> None:
    """A losing completed round trip must not be reported as a win."""
    result = BacktestEngine(BacktestConfig(initial_cash=Decimal("100"))).run({"AAA": _bars([10, 11, 10])}, _BuyThenSell())

    assert result.metrics.trade_count == 1
    assert result.metrics.win_rate == Decimal("0")


def test_backtest_forces_open_positions_closed_at_final_close() -> None:
    """The result must not retain an unmarked open position after the final bar."""
    result = BacktestEngine(BacktestConfig(initial_cash=Decimal("100"))).run({"AAA": _bars([10, 11, 13])}, _BuyAndHold())

    assert [(trade.side, trade.price) for trade in result.trades] == [(Side.BUY, Decimal("11")), (Side.SELL, Decimal("13"))]
    assert result.metrics.trade_count == 1


def test_backtest_applies_commission_and_directional_slippage_to_both_fills() -> None:
    """Costs must reduce proceeds on both sides of a simulated round trip."""
    result = BacktestEngine(
        BacktestConfig(initial_cash=Decimal("100000"), commission=Decimal("2"), slippage_bps=Decimal("100"))
    ).run({"AAA": _bars([10, 11, 10])}, _BuyThenSell())

    assert result.trades[0].price == Decimal("11.11")
    assert result.trades[1].price == Decimal("9.90")
    assert result.equity_curve[-1] == Decimal("99994.79")


def test_metrics_annualization_is_timeframe_aware() -> None:
    """Annualized metrics must use the caller's periods-per-year convention."""
    daily = calculate_metrics([Decimal("100"), Decimal("101")], 0, 0, periods_per_year=252)
    intraday = calculate_metrics([Decimal("100"), Decimal("101")], 0, 0, periods_per_year=252 * 390)

    assert intraday.annualized_return > daily.annualized_return


def test_profit_factor_is_infinite_when_all_realized_trades_win() -> None:
    """A strategy with no losses has an unbounded profit factor."""
    result = BacktestEngine(BacktestConfig(initial_cash=Decimal("100"))).run(
        {"AAA": _bars([10, 11, 12])}, _BuyThenSell()
    )

    assert result.metrics.profit_factor == Decimal("Infinity")


def test_walk_forward_trade_count_is_completed_round_trips() -> None:
    """Metrics trade count must not change to execution-leg count in sweeps."""
    parameters = (EmaParameters(2, 5, Decimal("1")),)
    results = run_walk_forward_sweep(
        {"AAA": _bars(list(range(10, 30)))},
        parameters,
        BacktestConfig(initial_cash=Decimal("100")),
        train_bars=5,
        test_bars=5,
    )

    for item in results:
        assert item.backtest.metrics.trade_count == len(item.backtest.realized_trades)


def test_walk_forward_runs_only_the_held_out_window() -> None:
    """Each result contains the non-overlapping test window, not its training bars."""
    series = {"AAA": _bars(list(range(10, 20)))}
    training_lengths: list[int] = []

    def factory(training: dict[str, tuple[Bar, ...]]) -> _NoOpStrategy:
        training_lengths.append(len(training["AAA"]))
        return _NoOpStrategy()

    windows = walk_forward(series, factory, train_bars=3, test_bars=2)

    assert training_lengths == [3, 3, 3]
    assert len(windows) == 3
    assert all(len(window.result.equity_curve) == 3 for window in windows)
    assert [window.test_start for window in windows] == [
        datetime(2024, 1, 4, tzinfo=UTC),
        datetime(2024, 1, 6, tzinfo=UTC),
        datetime(2024, 1, 8, tzinfo=UTC),
    ]


def test_simulation_rejects_oversized_parameter_grid_before_running_sweep() -> None:
    """A grid over the cap must fail before executing any backtests."""
    payload = SimulationRequest(strategy_id="ema-trend", symbols=["AAA"], fast_periods=list(range(1, 12)), slow_periods=list(range(20, 30)))
    with (
        patch("app.api.simulations.load_parquet_series", return_value={"AAA": _bars(list(range(10, 30)))}),
        patch("app.api.simulations.run_ema_sweep", side_effect=AssertionError("sweep must not run")),
        pytest.raises(ValueError, match="at most 100"),
    ):
        _execute_simulation(payload, "simulated.parquet")


def test_optimizer_generates_bounded_strategy_specific_candidates() -> None:
    """Optimization mode supplies candidates without requiring manual values."""
    ema = _optimization_values(SimulationRequest(strategy_id="ema-trend", symbols=["AAA"], optimize=True))
    rsi = _optimization_values(SimulationRequest(strategy_id="rsi-reversion", symbols=["AAA"], optimize=True))

    assert ema["fast_periods"]
    assert ema["slow_periods"]
    assert rsi["period"] == [7, 14, 21]


def test_optimizer_serializes_drawdown_constraint_as_decimal() -> None:
    """Optimization requests accept a negative decimal drawdown threshold."""
    payload = SimulationRequest(strategy_id="ema-trend", symbols=["AAA"], optimize=True, optimization_max_drawdown="-0.2")

    assert payload.optimization_max_drawdown == Decimal("-0.2")
