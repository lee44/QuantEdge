"""Deterministic, simulation-only parameter sweeps over historical OHLCV data."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from itertools import product
from pathlib import Path
from collections.abc import Sequence

from app.backtesting.engine import BacktestConfig, BacktestEngine, BacktestResult
from app.domain import Bar
from app.strategies.examples import EmaTrendStrategy


@dataclass(frozen=True, slots=True)
class EmaParameters:
    fast_period: int
    slow_period: int
    quantity: Decimal = Decimal("1")


@dataclass(frozen=True, slots=True)
class SweepResult:
    parameters: EmaParameters
    backtest: BacktestResult
    test: bool


def ema_parameter_grid(
    fast_periods: Sequence[int], slow_periods: Sequence[int], quantity: Decimal = Decimal("1")
) -> tuple[EmaParameters, ...]:
    """Return validated, de-duplicated EMA combinations in stable order."""
    result: list[EmaParameters] = []
    seen: set[tuple[int, int]] = set()
    for fast, slow in product(fast_periods, slow_periods):
        if fast <= 0 or slow <= fast:
            continue
        if (fast, slow) not in seen:
            result.append(EmaParameters(fast, slow, quantity))
            seen.add((fast, slow))
    if not result:
        raise ValueError("parameter grid contains no valid fast/slow EMA pairs")
    if quantity <= 0:
        raise ValueError("quantity must be positive")
    return tuple(result)


def load_parquet_series(
    path: str | Path,
    symbols: Sequence[str],
    start: datetime | None = None,
    end: datetime | None = None,
    max_bars_per_symbol: int | None = None,
) -> dict[str, tuple[Bar, ...]]:
    """Read only requested symbols/date range from the parquet archive."""
    try:
        import pyarrow.dataset as ds
    except ImportError as exc:
        raise RuntimeError("pyarrow is required to read parquet backtest data") from exc
    normalized = tuple(dict.fromkeys(symbol.upper().strip() for symbol in symbols if symbol.strip()))
    if not normalized:
        raise ValueError("at least one symbol is required")
    dataset = ds.dataset(Path(path), format="parquet")
    expression = ds.field("ticker").isin(list(normalized))
    if start is not None:
        expression = expression & (ds.field("timestamp") >= _utc(start))
    if end is not None:
        expression = expression & (ds.field("timestamp") < _utc(end))
    table = dataset.to_table(
        filter=expression,
        columns=["timestamp", "open", "high", "low", "close", "volume", "ticker"],
    )
    rows = sorted(table.to_pylist(), key=lambda row: (row["ticker"], row["timestamp"]))
    series: dict[str, list[Bar]] = {symbol: [] for symbol in normalized}
    for row in rows:
        symbol = str(row["ticker"]).upper()
        series.setdefault(symbol, []).append(
            Bar(symbol, _utc(row["timestamp"]), *(Decimal(str(row[name])) for name in ("open", "high", "low", "close")), int(row["volume"]), "PARQUET")
        )
    result = {
        symbol: tuple(bars[-max_bars_per_symbol:] if max_bars_per_symbol else bars)
        for symbol, bars in series.items()
        if bars
    }
    if not result:
        raise ValueError("no parquet bars matched the requested symbols and date range")
    return result


def run_ema_sweep(
    series: dict[str, Sequence[Bar]],
    parameters: Sequence[EmaParameters],
    config: BacktestConfig | None = None,
    test_fraction: Decimal = Decimal("0.3"),
) -> tuple[SweepResult, ...]:
    """Run each EMA configuration on train and held-out test bars.

    Ranking should use ``test=True`` rows. Train rows are returned for auditability,
    but are deliberately not used to select a winner by this function.
    """
    if not Decimal("0") < test_fraction < Decimal("1"):
        raise ValueError("test_fraction must be between 0 and 1")
    minimum = min(len(bars) for bars in series.values())
    split = minimum - int(Decimal(minimum) * test_fraction)
    if split <= 0 or split >= minimum:
        raise ValueError("series is too short for the requested test split")
    engine = BacktestEngine(config)
    output: list[SweepResult] = []
    for params in parameters:
        strategy = EmaTrendStrategy(params.fast_period, params.slow_period, params.quantity)
        train = {symbol: bars[:split] for symbol, bars in series.items()}
        test = {symbol: bars[split:] for symbol, bars in series.items()}
        # The training partition is used to explore the parameter combinations.
        # The test partition represents later, unseen market data and is kept
        # separate so it can show whether a combination generalizes beyond the
        # data that was used to choose it.
        #
        # Each combination is run on both partitions so callers can compare its
        # training and held-out performance. The test flag identifies which
        # result is safe to use when ranking combinations; selecting the winner
        # from the full history would favor a combination that overfits that
        # history and would no longer be an independent test.
        output.extend((SweepResult(params, engine.run(train, strategy), False),
                       SweepResult(params, engine.run(test, EmaTrendStrategy(params.fast_period, params.slow_period, params.quantity)), True)))
    return tuple(output)


def _utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)
