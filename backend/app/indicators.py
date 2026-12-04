"""Deterministic, Decimal-safe indicators over OHLCV bars."""

from collections.abc import Sequence
from decimal import Decimal

from app.domain import Bar


def _closes(bars: Sequence[Bar]) -> list[Decimal]:
    return [bar.close for bar in bars]


def sma(bars: Sequence[Bar], period: int) -> Decimal | None:
    values = _closes(bars)
    if period <= 0 or len(values) < period:
        return None
    return sum(values[-period:], Decimal("0")) / Decimal(period)


def ema(bars: Sequence[Bar], period: int) -> Decimal | None:
    values = _closes(bars)
    if period <= 0 or len(values) < period:
        return None
    result = sum(values[:period], Decimal("0")) / Decimal(period)
    alpha = Decimal("2") / Decimal(period + 1)
    for value in values[period:]:
        result = (value - result) * alpha + result
    return result


def rsi(bars: Sequence[Bar], period: int = 14) -> Decimal | None:
    values = _closes(bars)
    if period <= 0 or len(values) <= period:
        return None
    gains = [max(values[i] - values[i - 1], Decimal("0")) for i in range(1, len(values))]
    losses = [max(values[i - 1] - values[i], Decimal("0")) for i in range(1, len(values))]
    average_gain = sum(gains[:period], Decimal("0")) / Decimal(period)
    average_loss = sum(losses[:period], Decimal("0")) / Decimal(period)
    for gain, loss in zip(gains[period:], losses[period:]):
        average_gain = (average_gain * (period - 1) + gain) / Decimal(period)
        average_loss = (average_loss * (period - 1) + loss) / Decimal(period)
    if average_loss == 0:
        return Decimal("100")
    return Decimal("100") - Decimal("100") / (Decimal("1") + average_gain / average_loss)


def atr(bars: Sequence[Bar], period: int = 14) -> Decimal | None:
    if period <= 0 or len(bars) <= period:
        return None
    true_ranges = []
    for index, bar in enumerate(bars):
        previous_close = bars[index - 1].close if index else bar.close
        true_ranges.append(max(bar.high - bar.low, abs(bar.high - previous_close), abs(bar.low - previous_close)))
    return sum(true_ranges[-period:], Decimal("0")) / Decimal(period)
