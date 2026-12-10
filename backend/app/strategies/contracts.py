from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum
from collections.abc import Sequence
from typing import Protocol
from app.domain import Bar, Side

class Signal(StrEnum): BUY = "BUY"; SELL = "SELL"; HOLD = "HOLD"

@dataclass(frozen=True, slots=True)
class OrderProposal:
    symbol: str
    side: Side
    quantity: Decimal
    reason: str
    strategy_id: str

@dataclass(frozen=True, slots=True)
class StrategyContext:
    symbol: str
    bars: Sequence[Bar]

class Strategy(Protocol):
    strategy_id: str
    def evaluate(self, context: StrategyContext) -> OrderProposal | None: ...
