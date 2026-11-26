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

def walk_forward(series: dict[str, Sequence[Bar]], strategy_factory: Callable[[dict[str, Sequence[Bar]]], Strategy], train_bars: int, test_bars: int, engine: BacktestEngine | None = None) -> tuple[WalkForwardWindow, ...]:
    if train_bars <= 0 or test_bars <= 0: raise ValueError("train_bars and test_bars must be positive")
    engine = engine or BacktestEngine(); windows = []
    for start in range(0, min(len(bars) for bars in series.values()) - train_bars - test_bars + 1, test_bars):
        train_end = start + train_bars; test_end = train_end + test_bars
        test = {symbol: bars[start:test_end] for symbol, bars in series.items()}
        result = engine.run(test, strategy_factory({symbol: bars[start:train_end] for symbol, bars in series.items()}))
        windows.append(WalkForwardWindow(next(iter(test.values()))[0].timestamp, next(iter(test.values()))[train_end - start - 1].timestamp, next(iter(test.values()))[train_end - start].timestamp, next(iter(test.values()))[-1].timestamp, result))
    return tuple(windows)
