from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal
from enum import StrEnum
from uuid import uuid4

MONEY = Decimal("0.01")
QUANTITY = Decimal("0.000001")


class Side(StrEnum):
    BUY = "BUY"
    SELL = "SELL"


class OrderType(StrEnum):
    MARKET = "MARKET"
    LIMIT = "LIMIT"


class OrderStatus(StrEnum):
    CREATED = "CREATED"
    RISK_REJECTED = "RISK_REJECTED"
    APPROVED = "APPROVED"
    ACCEPTED = "ACCEPTED"
    SUBMITTED = "SUBMITTED"
    UNKNOWN = "UNKNOWN"
    FILLED = "FILLED"
    CANCELED = "CANCELED"
    REJECTED = "REJECTED"


@dataclass(frozen=True, slots=True)
class Quote:
    symbol: str
    bid: Decimal
    ask: Decimal
    last: Decimal
    timestamp: datetime
    source: str = "SIMULATED"


@dataclass(frozen=True, slots=True)
class Bar:
    symbol: str
    timestamp: datetime
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: int
    source: str = "SIMULATED_HISTORICAL"


@dataclass(slots=True)
class Position:
    symbol: str
    quantity: Decimal
    average_entry_price: Decimal

    def market_value(self, price: Decimal) -> Decimal:
        return (self.quantity * price).quantize(MONEY)


@dataclass(slots=True)
class Order:
    symbol: str
    side: Side
    quantity: Decimal
    order_type: OrderType
    idempotency_key: str
    limit_price: Decimal | None = None
    id: str = field(default_factory=lambda: str(uuid4()))
    client_order_id: str = field(default_factory=lambda: f"qe-{uuid4().hex}")
    broker_order_id: str | None = None
    status: OrderStatus = OrderStatus.CREATED
    filled_quantity: Decimal = Decimal("0")
    filled_average_price: Decimal | None = None
    rejection_reason: str | None = None
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = field(default_factory=lambda: datetime.now(UTC))


@dataclass(slots=True)
class Account:
    cash: Decimal = Decimal("100000.00")
    starting_equity: Decimal = Decimal("100000.00")
    positions: dict[str, Position] = field(default_factory=dict)
