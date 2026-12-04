from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal

from app.backtesting.data import validate_series
from app.backtesting.metrics import PerformanceMetrics, calculate_metrics
from app.domain import Bar, Side
from app.strategies.contracts import Strategy, StrategyContext


@dataclass(frozen=True, slots=True)
class BacktestConfig:
    initial_cash: Decimal = Decimal("100000")
    slippage_bps: Decimal = Decimal("0")
    commission: Decimal = Decimal("0")
    warmup_bars: int = 1


@dataclass(frozen=True, slots=True)
class Trade:
    symbol: str
    side: Side
    quantity: Decimal
    price: Decimal
    timestamp: object
    reason: str


@dataclass(frozen=True, slots=True)
class BacktestResult:
    equity_curve: tuple[Decimal, ...]
    trades: tuple[Trade, ...]
    metrics: PerformanceMetrics


class BacktestEngine:
    def __init__(self, config: BacktestConfig | None = None) -> None:
        self.config = config or BacktestConfig()

    def run(self, series: dict[str, Sequence[Bar]], strategy: Strategy) -> BacktestResult:
        data = validate_series(series)
        timeline = sorted({bar.timestamp for bars in data.values() for bar in bars})
        by_symbol = {symbol: {bar.timestamp: bar for bar in bars} for symbol, bars in data.items()}
        cash, positions = self.config.initial_cash, {symbol: Decimal("0") for symbol in data}
        equity = [cash]
        trades: list[Trade] = []
        wins = 0
        for point in timeline:
            for symbol, bars in data.items():
                current = by_symbol[symbol].get(point)
                if current is None:
                    continue
                history = tuple(bar for bar in bars if bar.timestamp < point)
                if len(history) < self.config.warmup_bars:
                    continue
                proposal = strategy.evaluate(StrategyContext(symbol, history))
                if proposal is None or proposal.quantity <= 0:
                    continue
                # Signals use only completed bars; fills happen at the next bar open.
                fill = current.open * (Decimal("1") + (self.config.slippage_bps / Decimal("10000") if proposal.side is Side.BUY else -self.config.slippage_bps / Decimal("10000")))
                cost = proposal.quantity * fill + self.config.commission
                if proposal.side is Side.BUY and cost > cash:
                    continue
                if proposal.side is Side.SELL and positions[symbol] < proposal.quantity:
                    continue
                cash += -cost if proposal.side is Side.BUY else proposal.quantity * fill - self.config.commission
                positions[symbol] += proposal.quantity if proposal.side is Side.BUY else -proposal.quantity
                trades.append(Trade(symbol, proposal.side, proposal.quantity, fill, current.timestamp, proposal.reason))
                if proposal.side is Side.SELL:
                    wins += 1 if fill > Decimal("0") else 0
            marked = cash + sum(quantity * by_symbol[symbol][point].close for symbol, quantity in positions.items() if point in by_symbol[symbol])
            equity.append(marked)
        return BacktestResult(tuple(equity), tuple(trades), calculate_metrics(equity, wins, len(trades)))
