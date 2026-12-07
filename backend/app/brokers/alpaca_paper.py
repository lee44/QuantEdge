from __future__ import annotations

from decimal import Decimal
from datetime import UTC, datetime

from app.brokers.base import BrokerOrderStatus
from app.domain import Account, Order, OrderStatus, Position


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
            from alpaca.trading.enums import OrderSide, TimeInForce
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
        if order.limit_price is not None:
            kwargs["limit_price"] = order.limit_price
        result = self._client.submit_order(request=request_type(**kwargs))
        return str(result.id)

    def account(self) -> Account:
        """Read the current Alpaca paper account and open positions.

        Returns:
            The account represented by Alpaca's paper-trading API.
        """
        account = self._client.get_account()
        positions: dict[str, Position] = {}
        for item in self._client.get_all_positions():
            positions[str(item.symbol)] = Position(
                symbol=str(item.symbol),
                quantity=Decimal(str(item.qty)),
                average_entry_price=Decimal(str(item.avg_entry_price)),
            )
        return Account(
            cash=Decimal(str(account.cash)),
            starting_equity=Decimal(str(account.equity)),
            positions=positions,
        )

    def order_history(self) -> list[dict[str, str | None]]:
        """Read the paper account's recent open and closed orders.

        Returns:
            Broker orders in descending submission order.
        """
        from alpaca.common.enums import Sort
        from alpaca.trading.enums import QueryOrderStatus
        from alpaca.trading.requests import GetOrdersRequest

        result: list[dict[str, str | None]] = []
        until: datetime | None = None
        while True:
            batch = self._client.get_orders(filter=GetOrdersRequest(
                status=QueryOrderStatus.ALL, limit=500, direction=Sort.DESC, until=until,
            ))
            for item in batch:
                submitted = item.submitted_at or item.created_at
                result.append({
                    "id": str(item.id),
                    "client_order_id": str(item.client_order_id or ""),
                    "symbol": str(item.symbol),
                    "side": str(item.side).rsplit(".", 1)[-1].upper(),
                    "quantity": str(item.qty or item.notional or ""),
                    "order_type": str(item.type).rsplit(".", 1)[-1].upper(),
                    "status": str(item.status).rsplit(".", 1)[-1].upper(),
                    "filled_quantity": str(item.filled_qty or "0"),
                    "filled_average_price": None if item.filled_avg_price is None else str(item.filled_avg_price),
                    "submitted_at": submitted.astimezone(UTC).isoformat() if submitted else None,
                })
            if len(batch) < 500:
                break
            oldest = batch[-1].submitted_at or batch[-1].created_at
            if oldest is None or oldest == until:
                break
            until = oldest
        return result

    def cancel(self, broker_order_id: str) -> None:
        self._client.cancel_order_by_id(broker_order_id)

    def status(self, broker_order_id: str) -> BrokerOrderStatus:
        result = self._client.get_order_by_id(broker_order_id)
        raw_status = str(result.status).lower().rsplit(".", 1)[-1]
        status = {"filled": OrderStatus.FILLED, "canceled": OrderStatus.CANCELED, "rejected": OrderStatus.REJECTED, "expired": OrderStatus.CANCELED}.get(raw_status, OrderStatus.SUBMITTED)
        quantity = Decimal(str(result.filled_qty or "0"))
        price = None if result.filled_avg_price is None else Decimal(str(result.filled_avg_price))
        return BrokerOrderStatus(status, quantity, price, str(getattr(result, "id", broker_order_id)) if quantity else None)
