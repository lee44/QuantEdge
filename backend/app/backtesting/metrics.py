from __future__ import annotations
from dataclasses import dataclass
from decimal import Decimal
from math import sqrt
from collections.abc import Sequence

@dataclass(frozen=True, slots=True)
class PerformanceMetrics:
    total_return: Decimal
    annualized_return: Decimal
    max_drawdown: Decimal
    sharpe_ratio: Decimal
    win_rate: Decimal
    trade_count: int

def calculate_metrics(equity: Sequence[Decimal], wins: int, trade_count: int, periods_per_year: int = 252) -> PerformanceMetrics:
    if not equity or equity[0] <= 0: raise ValueError("equity curve must start positive")
    total = equity[-1] / equity[0] - Decimal("1")
    years = Decimal(max(len(equity) - 1, 1)) / Decimal(periods_per_year)
    annual = (equity[-1] / equity[0]) ** (Decimal("1") / years) - Decimal("1") if equity[-1] > 0 else Decimal("-1")
    peak, drawdown = equity[0], Decimal("0")
    returns: list[Decimal] = []
    for previous, current in zip(equity, equity[1:]):
        peak = max(peak, current)
        drawdown = min(drawdown, current / peak - Decimal("1"))
        returns.append(current / previous - Decimal("1"))
    mean = sum(returns, Decimal("0")) / Decimal(len(returns) or 1)
    variance = sum((item - mean) ** 2 for item in returns) / Decimal(max(len(returns), 1))
    sharpe = (mean / Decimal(str(sqrt(float(variance))) or "1")) * Decimal(str(sqrt(periods_per_year))) if variance else Decimal("0")
    return PerformanceMetrics(total, annual, drawdown, sharpe, Decimal(wins) / Decimal(trade_count) if trade_count else Decimal("0"), trade_count)
