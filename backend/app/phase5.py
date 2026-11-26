from __future__ import annotations

from decimal import Decimal
from typing import Any

from app.domain import Bar


def summarize_symbol(symbol: str, bars: list[Bar], last: Decimal) -> dict[str, Any]:
    closes = [bar.close for bar in bars]
    short = sum(closes[-5:], Decimal("0")) / Decimal(min(5, len(closes)))
    long = sum(closes, Decimal("0")) / Decimal(len(closes))
    change = ((last - closes[0]) / closes[0] * Decimal("100")).quantize(Decimal("0.01"))
    return {
        "symbol": symbol,
        "last": last,
        "change_percent": change,
        "short_average": short.quantize(Decimal("0.01")),
        "long_average": long.quantize(Decimal("0.01")),
        "trend": "bullish" if short > long else "bearish" if short < long else "neutral",
        "volume": bars[-1].volume,
    }


def advisory(summary: dict[str, Any]) -> dict[str, Any]:
    trend = summary["trend"]
    action = "watch" if trend == "neutral" else "research_buy" if trend == "bullish" else "research_sell"
    return {
        "symbol": summary["symbol"],
        "action": action,
        "confidence": "low",
        "reason": f"The deterministic 5-bar average is {trend} relative to the available history.",
        "disclaimer": "Advisory analysis only. It does not place, modify, or cancel orders.",
    }
