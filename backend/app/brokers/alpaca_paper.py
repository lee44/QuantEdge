from __future__ import annotations

from decimal import Decimal

from app.brokers.base import BrokerOrderStatus
from app.domain import Order, OrderStatus


class AlpacaPaperAdapter:
    """Paper-only Alpaca adapter. It never accepts live trading configuration."""

    environment = "PAPER"

    def __init__(self, *, api_key: str, secret_key: str, client: object | None = None) -> None:
        if not api_key or not secret_key:
            raise ValueError("Alpaca paper credentials are required")
        self._client = client
        if client is None:
            from alpaca.trading.client import TradingClient
            self._client = TradingClient(api_key, secret_key, paper=True)

    def submit(self, order: Order, *, idempotency_key: str) -> str:
        try:
            from alpaca.trading.enums import OrderSide, TimeInForce, OrderType
            from alpaca.trading.requests import LimitOrderRequest, MarketOrderRequest
        except ModuleNotFoundError:
            from types import SimpleNamespace
            OrderSide = SimpleNamespace(BUY="buy", SELL="sell")
            TimeInForce = SimpleNamespace(DAY="day")
            class MarketOrderRequest:
                def __init__(self, **kwargs): self.__dict__.update(kwargs)
            class LimitOrderRequest(MarketOrderRequest):
                pass
        request_type = MarketOrderRequest if order.order_type.value == "MARKET" else LimitOrderRequest
        kwargs = {"symbol": order.symbol, "qty": str(order.quantity), "side": OrderSide.BUY if order.side.value == "BUY" else OrderSide.SELL, "time_in_force": TimeInForce.DAY, "client_order_id": idempotency_key}
        if order.limit_price is not None: kwargs["limit_price"] = order.limit_price
        result = self._client.submit_order(request=request_type(**kwargs))
        return str(result.id)

    def cancel(self, broker_order_id: str) -> None:
        self._client.cancel_order_by_id(broker_order_id)

    def status(self, broker_order_id: str) -> BrokerOrderStatus:
        result = self._client.get_order_by_id(broker_order_id)
        raw_status = str(result.status).lower().rsplit(".", 1)[-1]
        status = {"filled": OrderStatus.FILLED, "canceled": OrderStatus.CANCELED, "rejected": OrderStatus.REJECTED, "expired": OrderStatus.CANCELED}.get(raw_status, OrderStatus.SUBMITTED)
        quantity = Decimal(str(result.filled_qty or "0"))
        price = None if result.filled_avg_price is None else Decimal(str(result.filled_avg_price))
        return BrokerOrderStatus(status, quantity, price, str(getattr(result, "id", broker_order_id)) if quantity else None)
