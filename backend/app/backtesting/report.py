from dataclasses import asdict
from decimal import Decimal
from app.backtesting.engine import BacktestResult

def benchmark_comparison(result: BacktestResult, benchmark: BacktestResult) -> dict[str, Decimal]:
    return {"excess_return": result.metrics.total_return - benchmark.metrics.total_return, "excess_annualized_return": result.metrics.annualized_return - benchmark.metrics.annualized_return, "drawdown_difference": result.metrics.max_drawdown - benchmark.metrics.max_drawdown}

def report(result: BacktestResult, benchmark: BacktestResult | None = None) -> dict[str, object]:
    output: dict[str, object] = {"metrics": asdict(result.metrics), "trades": [asdict(trade) for trade in result.trades]}
    if benchmark: output["benchmark"] = benchmark_comparison(result, benchmark)
    return output
