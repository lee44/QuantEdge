"""Run a simulation-only EMA parameter sweep against a parquet archive.

Example:
  python scripts/run_ema_sweep.py --file ../market_data/stocks_bars_1m.parquet \
    --symbols AAPL MSFT --fast 3 5 8  --slow 15 20 30 --top 10
"""
from __future__ import annotations

import argparse
import json
from decimal import Decimal
from pathlib import Path

from app.backtesting.sweep import ema_parameter_grid, load_parquet_series, run_ema_sweep


def main() -> None:
    parser = argparse.ArgumentParser(description="Run a held-out EMA backtest parameter sweep")
    parser.add_argument("--file", type=Path, required=True)
    parser.add_argument("--symbols", nargs="+", required=True)
    parser.add_argument("--fast", nargs="+", type=int, required=True)
    parser.add_argument("--slow", nargs="+", type=int, required=True)
    parser.add_argument("--quantity", default="1")
    parser.add_argument("--initial-cash", default="100000")
    parser.add_argument("--test-fraction", default="0.3")
    parser.add_argument("--top", type=int, default=10)
    args = parser.parse_args()
    if args.top <= 0:
        parser.error("--top must be positive")
    series = load_parquet_series(args.file, args.symbols)
    parameters = ema_parameter_grid(args.fast, args.slow, Decimal(args.quantity))
    results = run_ema_sweep(
        series,
        parameters,
        test_fraction=Decimal(args.test_fraction),
    )
    held_out = sorted((item for item in results if item.test), key=lambda item: item.backtest.metrics.sharpe_ratio, reverse=True)
    print(json.dumps([
        {
            "fast_period": item.parameters.fast_period,
            "slow_period": item.parameters.slow_period,
            "total_return": str(item.backtest.metrics.total_return),
            "max_drawdown": str(item.backtest.metrics.max_drawdown),
            "sharpe_ratio": str(item.backtest.metrics.sharpe_ratio),
            "trade_count": item.backtest.metrics.trade_count,
        }
        for item in held_out[:args.top]
    ], indent=2))


if __name__ == "__main__":
    main()
