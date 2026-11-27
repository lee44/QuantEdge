from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from app.backtesting.sweep import ema_parameter_grid, run_ema_sweep
from app.api.simulations import serialize, serialize_parameters
from app.domain import Bar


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


def test_simulation_parameter_serializer_handles_decimal() -> None:
    parameters = ema_parameter_grid([2], [5])[0]

    assert serialize_parameters(parameters) == {"fast_period": 2, "slow_period": 5, "quantity": "1"}
