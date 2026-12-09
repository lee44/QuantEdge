from __future__ import annotations

from dataclasses import asdict
from decimal import Decimal

from app.backtesting.engine import BacktestResult


def benchmark_comparison(result: BacktestResult, benchmark: BacktestResult) -> dict[str, Decimal]:
    """Compare compatible strategy and benchmark performance metrics.

    Args:
        result: Strategy backtest result.
        benchmark: Result produced over the same comparable period.

    Returns:
        Excess return, annualized return, drawdown, volatility, and Sharpe differences.

    Raises:
        ValueError: If explicit result metadata declares incompatible timeframes.
    """
    result_timeframe = result.metadata.get("timeframe")
    benchmark_timeframe = benchmark.metadata.get("timeframe")
    if result_timeframe not in (None, "auto") and benchmark_timeframe not in (None, "auto") and result_timeframe != benchmark_timeframe:
        raise ValueError("strategy and benchmark timeframes must match")
    return {
        "excess_return": result.metrics.total_return - benchmark.metrics.total_return,
        "excess_annualized_return": result.metrics.annualized_return - benchmark.metrics.annualized_return,
        "drawdown_difference": result.metrics.max_drawdown - benchmark.metrics.max_drawdown,
        "volatility_difference": result.metrics.volatility - benchmark.metrics.volatility,
        "sharpe_difference": result.metrics.sharpe_ratio - benchmark.metrics.sharpe_ratio,
    }


def report(result: BacktestResult, benchmark: BacktestResult | None = None) -> dict[str, object]:
    """Serialize a backtest result for persistence or presentation.

    Args:
        result: Strategy backtest result to serialize.
        benchmark: Optional compatible benchmark result for comparison.

    Returns:
        Report containing metadata, metrics, execution legs, and round trips.
    """
    output: dict[str, object] = {
        "metadata": dict(result.metadata),
        "metrics": asdict(result.metrics),
        "trades": [asdict(trade) for trade in result.trades],
        "realized_trades": [asdict(trade) for trade in result.realized_trades],
        "equity_curve": list(result.equity_curve),
    }
    if benchmark is not None:
        output["benchmark"] = benchmark_comparison(result, benchmark)
    return output
