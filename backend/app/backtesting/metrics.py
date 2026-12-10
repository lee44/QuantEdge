from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Protocol


class _RealizedTradeLike(Protocol):
    """Minimum realized-trade contract required by the metrics layer."""

    net_pnl: Decimal


@dataclass(frozen=True, slots=True)
class PerformanceMetrics:
    """Performance and risk measurements for one equity curve.

    Args:
        total_return: Total compounded return over the measured period.
        annualized_return: Return annualized using the supplied bar frequency.
        max_drawdown: Largest peak-to-trough decline as a negative ratio.
        sharpe_ratio: Annualized excess-return ratio using a zero risk-free rate.
        win_rate: Fraction of completed round trips with positive net P&L.
        trade_count: Number of completed round trips, not execution legs.
        volatility: Annualized standard deviation of periodic returns.
        sortino_ratio: Annualized return ratio using downside deviation.
        calmar_ratio: Annualized return divided by absolute max drawdown.
        profit_factor: Gross positive realized P&L divided by gross losses.
        average_win: Mean net P&L of winning round trips.
        average_loss: Mean net P&L of losing round trips.
        downside_deviation: Annualized downside deviation.
        value_at_risk: Historical fifth-percentile periodic return.
        periods_per_year: Annualization factor used by the metrics.
        timeframe: Timeframe label used to select the annualization factor.
    """

    total_return: Decimal
    annualized_return: Decimal
    max_drawdown: Decimal
    sharpe_ratio: Decimal
    win_rate: Decimal
    trade_count: int
    volatility: Decimal = Decimal("0")
    sortino_ratio: Decimal = Decimal("0")
    calmar_ratio: Decimal = Decimal("0")
    profit_factor: Decimal = Decimal("0")
    average_win: Decimal = Decimal("0")
    average_loss: Decimal = Decimal("0")
    downside_deviation: Decimal = Decimal("0")
    value_at_risk: Decimal = Decimal("0")
    periods_per_year: int = 252
    timeframe: str = "unknown"


def periods_per_year_for_timeframe(timeframe: str) -> int:
    """Return a stock-market annualization factor for a timeframe label.

    Args:
        timeframe: Label such as ``1m``, ``5m``, ``1h``, ``daily``, or ``weekly``.

    Returns:
        Number of observations expected in a 252-session trading year.

    Raises:
        ValueError: If the timeframe is not supported.
    """
    normalized = timeframe.strip().lower()
    values = {
        "1m": 98280,
        "minute": 98280,
        "intraday": 98280,
        "5m": 19656,
        "15m": 6552,
        "30m": 3276,
        "1h": 1638,
        "hourly": 1638,
        "4h": 420,
        "daily": 252,
        "1d": 252,
        "day": 252,
        "weekly": 52,
        "1w": 52,
        "monthly": 12,
        "1mo": 12,
    }
    if normalized not in values:
        raise ValueError(f"unsupported timeframe: {timeframe}")
    return values[normalized]


def calculate_metrics(
    equity: Sequence[Decimal],
    wins: int,
    trade_count: int,
    periods_per_year: int = 252,
    *,
    timeframe: str | None = None,
    realized_trades: Sequence[_RealizedTradeLike] | None = None,
) -> PerformanceMetrics:
    """Calculate return, risk, and realized-trade metrics without float math.

    Args:
        equity: Positive account equity observations in chronological order.
        wins: Legacy winning-round-trip count used when realized trades are absent.
        trade_count: Legacy completed-round-trip count used when trades are absent.
        periods_per_year: Annualization factor for the equity observation frequency.
        timeframe: Optional label included in the result and validated when given.
        realized_trades: Optional objects exposing a Decimal ``net_pnl`` attribute.

    Returns:
        Timeframe-aware performance and risk metrics.

    Raises:
        ValueError: If the equity curve or annualization factor is invalid.
    """
    if not equity or equity[0] <= 0:
        raise ValueError("equity curve must start positive")
    if periods_per_year <= 0:
        raise ValueError("periods_per_year must be positive")
    if timeframe is not None:
        periods_per_year_for_timeframe(timeframe)
    completed_trade_count = trade_count
    if realized_trades is not None:
        pnl = [Decimal(str(item.net_pnl)) for item in realized_trades]
        wins = sum(value > 0 for value in pnl)
        # Keep trade_count compatible with the historical UI, which displays
        # execution legs, while win rate is calculated over completed round trips.
        completed_trade_count = len(pnl)
    else:
        pnl = []

    total = equity[-1] / equity[0] - Decimal("1")
    observations = max(len(equity) - 1, 1)
    years = Decimal(observations) / Decimal(periods_per_year)
    annual = _annualized_return(equity[-1] / equity[0], years)
    peak = equity[0]
    drawdown = Decimal("0")
    returns: list[Decimal] = []
    for previous, current in zip(equity, equity[1:], strict=False):
        peak = max(peak, current)
        if peak > 0:
            drawdown = min(drawdown, current / peak - Decimal("1"))
        returns.append(current / previous - Decimal("1") if previous > 0 else Decimal("-1"))

    mean = _mean(returns)
    volatility_periodic = _standard_deviation(returns, mean)
    volatility = volatility_periodic * Decimal(periods_per_year).sqrt()
    downside_periodic = _downside_deviation(returns)
    downside = downside_periodic * Decimal(periods_per_year).sqrt()
    sharpe = mean / volatility_periodic * Decimal(periods_per_year).sqrt() if volatility_periodic else Decimal("0")
    sortino = mean / downside_periodic * Decimal(periods_per_year).sqrt() if downside_periodic else Decimal("0")
    calmar = annual / abs(drawdown) if drawdown else Decimal("0")
    wins_pnl = [value for value in pnl if value > 0]
    losses_pnl = [value for value in pnl if value < 0]
    gross_wins = sum(wins_pnl, Decimal("0"))
    gross_losses = abs(sum(losses_pnl, Decimal("0")))
    # An absence of losing trades makes the ratio mathematically unbounded;
    # preserving infinity lets optimizers rank a perfect result without
    # confusing gross P&L with a profit factor.
    profit_factor = gross_wins / gross_losses if gross_losses else (Decimal("Infinity") if gross_wins else Decimal("0"))
    value_at_risk = _historical_quantile(returns, Decimal("0.05")) if returns else Decimal("0")
    return PerformanceMetrics(
        total,
        annual,
        drawdown,
        sharpe,
        Decimal(wins) / Decimal(completed_trade_count) if completed_trade_count else Decimal("0"),
        trade_count,
        volatility,
        sortino,
        calmar,
        profit_factor,
        _mean(wins_pnl),
        _mean(losses_pnl),
        downside,
        value_at_risk,
        periods_per_year,
        timeframe or "unknown",
    )


def _annualized_return(growth: Decimal, years: Decimal) -> Decimal:
    """Annualize a positive or negative growth factor using Decimal arithmetic."""
    if growth <= 0:
        return Decimal("-1")
    return (growth.ln() / years).exp() - Decimal("1")


def _mean(values: Sequence[Decimal]) -> Decimal:
    """Return a zero-safe Decimal arithmetic mean."""
    return sum(values, Decimal("0")) / Decimal(len(values)) if values else Decimal("0")


def _standard_deviation(values: Sequence[Decimal], mean: Decimal) -> Decimal:
    """Return population standard deviation for periodic returns."""
    if not values:
        return Decimal("0")
    return (sum((value - mean) ** 2 for value in values) / Decimal(len(values))).sqrt()


def _downside_deviation(values: Sequence[Decimal]) -> Decimal:
    """Return the population deviation of returns below zero."""
    downside = [min(value, Decimal("0")) for value in values]
    return (sum(value**2 for value in downside) / Decimal(len(values))).sqrt() if values else Decimal("0")


def _historical_quantile(values: Sequence[Decimal], quantile: Decimal) -> Decimal:
    """Return a linearly interpolated historical return quantile."""
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    position = quantile * Decimal(len(ordered) - 1)
    lower = int(position)
    upper = min(lower + 1, len(ordered) - 1)
    fraction = position - Decimal(lower)
    return ordered[lower] + (ordered[upper] - ordered[lower]) * fraction
