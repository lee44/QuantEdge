from __future__ import annotations

from decimal import Decimal
from typing import Protocol

from app.domain import Order, OrderStatus


class BrokerOrderStatus:
    def __init__(self, status: OrderStatus, quantity: Decimal, price: Decimal | None, execution_id: str | None = None) -> None:
        self.status = status
        self.quantity = quantity
        self.price = price
        self.execution_id = execution_id


class BrokerAdapter(Protocol):
    environment: str

    def submit(self, order: Order, *, idempotency_key: str) -> str: ...
    def cancel(self, broker_order_id: str) -> None: ...
    def status(self, broker_order_id: str) -> BrokerOrderStatus: ...
