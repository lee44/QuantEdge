from __future__ import annotations
from dataclasses import dataclass
from collections.abc import Sequence, Callable
from app.domain import Bar
from app.backtesting.engine import BacktestEngine, BacktestResult
from app.strategies.contracts import Strategy

@dataclass(frozen=True, slots=True)
class WalkForwardWindow:
    training_start: object
    training_end: object
    test_start: object
    test_end: object
    result: BacktestResult

def walk_forward(
    series: dict[str, Sequence[Bar]],
    strategy_factory: Callable[[dict[str, Sequence[Bar]]], Strategy],
    train_bars: int,
    test_bars: int,
    engine: BacktestEngine | None = None,
    step_size: int | None = None,
) -> tuple[WalkForwardWindow, ...]:
    """Run non-overlapping held-out windows with prior bars as context only.

    Args:
        series: Chronological bars grouped by symbol.
        strategy_factory: Creates a strategy from each training partition.
        train_bars: Number of preceding bars used for strategy training/context.
        test_bars: Number of tradable bars in each held-out window.
        step_size: Number of bars to advance between windows; defaults to test_bars.
        engine: Optional engine carrying execution and cost assumptions.

    Returns:
        Walk-forward windows whose result equity curves contain only held-out bars.

    Raises:
        ValueError: If the partitions are not positive or the series is too short.
    """
    if train_bars <= 0 or test_bars <= 0:
        raise ValueError("train_bars and test_bars must be positive")
    step = step_size or test_bars
    if step <= 0:
        raise ValueError("step_size must be positive")
    if not series or any(len(bars) < train_bars + test_bars for bars in series.values()):
        raise ValueError("series is too short for the requested walk-forward windows")
    engine = engine or BacktestEngine()
    windows: list[WalkForwardWindow] = []
    minimum = min(len(bars) for bars in series.values())
    for start in range(0, minimum - train_bars - test_bars + 1, step):
        train_end = start + train_bars
        test_end = train_end + test_bars
        training = {symbol: tuple(bars[start:train_end]) for symbol, bars in series.items()}
        test = {symbol: tuple(bars[train_end:test_end]) for symbol, bars in series.items()}
        strategy = strategy_factory(training)
        result = engine.run(test, strategy, context_series=training)
        reference = next(iter(test.values()))
        windows.append(
            WalkForwardWindow(
                reference[0].timestamp,
                training[next(iter(training))][-1].timestamp,
                reference[0].timestamp,
                reference[-1].timestamp,
                result,
            )
        )
    return tuple(windows)
