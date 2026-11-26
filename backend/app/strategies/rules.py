"""Allowlisted JSON rules. No eval, imports, calls, or arbitrary expressions."""
from decimal import Decimal
from typing import Any
from app.domain import Bar, Side
from app.indicators import ema, rsi, sma
from app.strategies.contracts import OrderProposal, StrategyContext

def evaluate_rule(rule: dict[str, Any], bars: tuple[Bar, ...]) -> OrderProposal | None:
    if rule.get("action") not in {"BUY", "SELL"}: raise ValueError("action must be BUY or SELL")
    indicator = rule.get("indicator", {})
    name = indicator.get("name")
    period = indicator.get("period")
    if name not in {"sma", "ema", "rsi"} or not isinstance(period, int) or not 1 <= period <= 200:
        raise ValueError("unsupported indicator rule")
    value = {"sma": sma, "ema": ema, "rsi": rsi}[name](bars, period)
    threshold = Decimal(str(rule.get("threshold")))
    operator = rule.get("operator")
    if value is None or operator not in {"gt", "gte", "lt", "lte"}: return None
    matched = {"gt": value > threshold, "gte": value >= threshold, "lt": value < threshold, "lte": value <= threshold}[operator]
    if not matched: return None
    return OrderProposal(bars[-1].symbol, Side(rule["action"]), Decimal(str(rule["quantity"])), str(rule.get("reason", "JSON rule matched")), str(rule.get("strategy_id", "json-rule")))

def evaluate_json_strategy(strategy: dict[str, Any], context: StrategyContext) -> OrderProposal | None:
    return evaluate_rule(strategy, context.bars)
