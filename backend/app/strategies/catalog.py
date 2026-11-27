"""Research strategy catalog. Strategies only propose orders; they never call brokers."""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from collections.abc import Sequence

from app.domain import Bar, Side
from app.indicators import atr, ema, rsi, sma
from app.strategies.contracts import OrderProposal, Strategy, StrategyContext

@dataclass(frozen=True, slots=True)
class StrategyInfo:
    strategy_id: str
    name: str
    explanation: str
    parameters: tuple[str, ...]

STRATEGY_CATALOG: tuple[StrategyInfo, ...] = (
    StrategyInfo("sma-crossover", "SMA crossover", "Buys when a short simple moving average rises above a long average and sells on the reverse cross.", ("fast_period", "slow_period", "quantity")),
    StrategyInfo("rsi-reversion", "RSI mean reversion", "Buys oversold readings and sells overbought readings, expecting extreme moves to revert.", ("period", "oversold", "overbought", "quantity")),
    StrategyInfo("macd-trend", "MACD trend", "Uses the difference between fast and slow EMAs and its signal line to measure momentum and trend changes.", ("fast_period", "slow_period", "signal_period", "quantity")),
    StrategyInfo("bollinger-reversion", "Bollinger Bands", "Trades prices that move beyond volatility bands, expecting a return toward the moving average.", ("period", "deviation", "quantity")),
    StrategyInfo("momentum", "Momentum", "Buys after a positive lookback return and sells after a negative lookback return.", ("lookback", "threshold", "quantity")),
    StrategyInfo("breakout", "Price breakout", "Buys when price exceeds the recent high and sells when it breaks below the recent low.", ("lookback", "quantity")),
    StrategyInfo("volume-confirmed", "Volume confirmation", "Only acts on directional price movement when current volume exceeds its recent average.", ("lookback", "volume_multiplier", "quantity")),
    StrategyInfo("atr-volatility", "ATR volatility", "Uses average true range to scale a position so more volatile instruments receive smaller quantities.", ("period", "risk_budget", "quantity")),
    StrategyInfo("pairs-spread", "Pairs/statistical arbitrage", "Trades the spread between two historically related assets; requires multi-symbol context and a hedge ratio.", ("hedge_ratio", "entry_zscore", "exit_zscore")),
    StrategyInfo("ml-extension", "Machine-learning extension", "A guarded extension point for externally trained predictions; predictions must be converted into proposals and validated out of sample.", ("model_id", "threshold", "quantity")),
)

def strategy_catalog() -> tuple[StrategyInfo, ...]: return STRATEGY_CATALOG

def _proposal(context: StrategyContext, side: Side, quantity: Decimal, reason: str, strategy_id: str) -> OrderProposal:
    return OrderProposal(context.symbol, side, quantity, reason, strategy_id)

class SmaCrossoverStrategy:
    strategy_id = "sma-crossover"
    def __init__(self, fast_period: int = 5, slow_period: int = 20, quantity: Decimal = Decimal("1")) -> None:
        if fast_period <= 0 or slow_period <= fast_period or quantity <= 0: raise ValueError("invalid SMA configuration")
        self.fast_period, self.slow_period, self.quantity = fast_period, slow_period, quantity
    def evaluate(self, context: StrategyContext) -> OrderProposal | None:
        fast, slow = sma(context.bars, self.fast_period), sma(context.bars, self.slow_period)
        if fast is None or slow is None: return None
        return _proposal(context, Side.BUY if fast > slow else Side.SELL, self.quantity, "SMA trend relationship", self.strategy_id)

class RsiReversionStrategy:
    strategy_id = "rsi-reversion"
    def __init__(self, period: int = 14, oversold: Decimal = Decimal("30"), overbought: Decimal = Decimal("70"), quantity: Decimal = Decimal("1")) -> None:
        if period <= 0 or not 0 < oversold < overbought < 100 or quantity <= 0: raise ValueError("invalid RSI configuration")
        self.period, self.oversold, self.overbought, self.quantity = period, oversold, overbought, quantity
    def evaluate(self, context: StrategyContext) -> OrderProposal | None:
        value = rsi(context.bars, self.period)
        if value is None or self.oversold < value < self.overbought: return None
        return _proposal(context, Side.BUY if value <= self.oversold else Side.SELL, self.quantity, f"RSI {value}", self.strategy_id)

def _window(values: Sequence[Decimal], period: int) -> tuple[Decimal, Decimal] | None:
    if period <= 0 or len(values) < period: return None
    mean = sum(values[-period:], Decimal("0")) / Decimal(period)
    variance = sum((value - mean) ** 2 for value in values[-period:]) / Decimal(period)
    from decimal import getcontext
    return mean, variance.sqrt(context=getcontext())

class BollingerReversionStrategy:
    strategy_id = "bollinger-reversion"
    def __init__(self, period: int = 20, deviation: Decimal = Decimal("2"), quantity: Decimal = Decimal("1")) -> None:
        if period <= 1 or deviation <= 0 or quantity <= 0: raise ValueError("invalid Bollinger configuration")
        self.period, self.deviation, self.quantity = period, deviation, quantity
    def evaluate(self, context: StrategyContext) -> OrderProposal | None:
        band = _window([bar.close for bar in context.bars], self.period)
        if band is None: return None
        mean, spread = band; price = context.bars[-1].close
        if price < mean - self.deviation * spread: return _proposal(context, Side.BUY, self.quantity, "below lower Bollinger band", self.strategy_id)
        if price > mean + self.deviation * spread: return _proposal(context, Side.SELL, self.quantity, "above upper Bollinger band", self.strategy_id)
        return None

class BreakoutStrategy:
    strategy_id = "breakout"
    def __init__(self, lookback: int = 20, quantity: Decimal = Decimal("1")) -> None:
        if lookback <= 0 or quantity <= 0: raise ValueError("invalid breakout configuration")
        self.lookback, self.quantity = lookback, quantity
    def evaluate(self, context: StrategyContext) -> OrderProposal | None:
        if len(context.bars) <= self.lookback: return None
        previous = context.bars[-self.lookback - 1:-1]; price = context.bars[-1].close
        high, low = max(bar.high for bar in previous), min(bar.low for bar in previous)
        if price > high: return _proposal(context, Side.BUY, self.quantity, "upper range breakout", self.strategy_id)
        if price < low: return _proposal(context, Side.SELL, self.quantity, "lower range breakout", self.strategy_id)
        return None

