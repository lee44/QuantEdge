from __future__ import annotations

from decimal import Decimal
from datetime import UTC, datetime, timedelta
from typing import Any

from app.brokers.base import BrokerOrderStatus
from app.domain import Account, Order, OrderStatus, Position, Quote
from app.services.alpaca_market import alpaca_quote, alpaca_snapshot


class AlpacaBrokerAdapter:
    """Alpaca adapter bound to one paper or live endpoint."""

    def __init__(self, *, api_key: str, secret_key: str, paper: bool, client: object | None = None) -> None:
        """Initialize a user-specific Alpaca client.

        Args:
            api_key: Alpaca account key.
            secret_key: Matching secret.
            paper: Whether to use the paper endpoint.
            client: Deterministic injected test client.
        """
        if not api_key or not secret_key:
            raise ValueError("Alpaca credentials are required")
        self.environment = "PAPER" if paper else "LIVE"
        self._api_key = api_key
        self._secret_key = secret_key
        self._client: Any = client
        if client is None:
            from alpaca.trading.client import TradingClient
            self._client = TradingClient(api_key, secret_key, paper=paper)

    def submit(self, order: Order, *, idempotency_key: str) -> str:
        """Submit a persisted intent using its globally unique client ID.

        Args:
            order: Persisted order intent.
            idempotency_key: Caller key retained for the broker protocol.

        Returns:
            Alpaca order ID.
        """
        from alpaca.trading.enums import OrderSide, TimeInForce
        from alpaca.trading.requests import LimitOrderRequest, MarketOrderRequest
        request_type = MarketOrderRequest if order.order_type.value == "MARKET" else LimitOrderRequest
        kwargs: dict[str, Any] = {"symbol": order.symbol, "qty": str(order.quantity), "side": OrderSide.BUY if order.side.value == "BUY" else OrderSide.SELL, "time_in_force": TimeInForce.DAY, "client_order_id": order.client_order_id}
        if order.limit_price is not None:
            kwargs["limit_price"] = str(order.limit_price)
        result = self._client.submit_order(request=request_type(**kwargs))
        return str(result.id)

    def account_id(self) -> str:
        """Read the authoritative broker account ID.

        Returns:
            Alpaca account ID.
        """
        account_id = getattr(self._client.get_account(), "id", None)
        if not account_id:
            raise ValueError("Alpaca account ID is unavailable")
        return str(account_id)

    def buying_power(self) -> Decimal:
        """Read broker buying power after its open-order reservations.

        Returns:
            Nonnegative Alpaca buying power.
        """
        value = Decimal(str(self._client.get_account().buying_power))
        if value < 0:
            raise ValueError("Alpaca buying power is invalid")
        return value

    def quote(self, symbol: str) -> Quote:
        """Read and validate a recent IEX bid and ask.

        Args:
            symbol: Stock symbol.

        Returns:
            Fresh broker-sourced quote.

        Raises:
            ValueError: The quote is stale or invalid.
        """
        raw = alpaca_quote(symbol, self._api_key, self._secret_key)
        timestamp = datetime.fromisoformat(str(raw["t"]).replace("Z", "+00:00")).astimezone(UTC)
        bid = Decimal(str(raw["bp"]))
        ask = Decimal(str(raw["ap"]))
        if not datetime.now(UTC) - timedelta(seconds=30) <= timestamp <= datetime.now(UTC) + timedelta(seconds=5):
            raise ValueError("Alpaca quote is stale")
        if bid <= 0 or ask <= 0 or ask < bid:
            raise ValueError("Alpaca quote is unavailable")
        return Quote(symbol.upper().strip(), bid, ask, (bid + ask) / 2, timestamp, "ALPACA_IEX")

    def valuation_quote(self, symbol: str) -> Quote:
        """Read provider's latest trade for display outside market hours.

        Args:
            symbol: Stock symbol.

        Returns:
            Alpaca latest-trade price with its actual timestamp.
        """
        raw = alpaca_snapshot(symbol, self._api_key, self._secret_key).get("latestTrade")
        if not isinstance(raw, dict):
            raise ValueError("Alpaca latest trade is unavailable")
        price = Decimal(str(raw["p"]))
        timestamp = datetime.fromisoformat(str(raw["t"]).replace("Z", "+00:00")).astimezone(UTC)
        if price <= 0:
            raise ValueError("Alpaca latest trade is invalid")
        return Quote(symbol.upper().strip(), price, price, price, timestamp, "ALPACA_IEX_LAST_TRADE")

    def lookup_by_client_order_id(self, client_order_id: str) -> tuple[str, BrokerOrderStatus] | None:
        """Look up an uncertain submission without resending it.

        Args:
            client_order_id: Client ID persisted before broker submission.

        Returns:
            Broker order ID and status, or none on an authoritative 404.
        """
        try:
            result = self._client.get_order_by_client_id(client_order_id)
        except Exception as exc:
            if getattr(exc, "status_code", None) == 404:
                return None
            raise
        return str(result.id), self._order_status(result)

    def account(self) -> Account:
        """Read this Alpaca account and open positions.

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
        """Read this account's recent open and closed orders.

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

    def open_order_count(self) -> int:
        """Count broker open orders for conservative risk evaluation.

        Returns:
            Authoritative open order count from this Alpaca account.
        """
        from alpaca.trading.enums import QueryOrderStatus
        from alpaca.trading.requests import GetOrdersRequest

        return len(self._client.get_orders(filter=GetOrdersRequest(status=QueryOrderStatus.OPEN, limit=500)))

    def cancel(self, broker_order_id: str) -> None:
        """Request cancellation at this account's broker endpoint.

        Args:
            broker_order_id: Alpaca order ID.
        """
        self._client.cancel_order_by_id(broker_order_id)

    def status(self, broker_order_id: str) -> BrokerOrderStatus:
        """Read cumulative broker order status.

        Args:
            broker_order_id: Alpaca order ID.

        Returns:
            Cumulative broker fill state.
        """
        result = self._client.get_order_by_id(broker_order_id)
        return self._order_status(result)

    def _order_status(self, result: Any) -> BrokerOrderStatus:
        """Normalize a broker order response.

        Args:
            result: Alpaca order object.

        Returns:
            Cumulative broker fill state.
        """
        raw_status = str(result.status).lower().rsplit(".", 1)[-1]
        status = {"filled": OrderStatus.FILLED, "canceled": OrderStatus.CANCELED, "rejected": OrderStatus.REJECTED, "expired": OrderStatus.CANCELED}.get(raw_status, OrderStatus.SUBMITTED)
        quantity = Decimal(str(result.filled_qty or "0"))
        price = None if result.filled_avg_price is None else Decimal(str(result.filled_avg_price))
        execution_id = f"{result.id}:{quantity}:{price}" if quantity else None
        return BrokerOrderStatus(status, quantity, price, execution_id)


class AlpacaPaperAdapter(AlpacaBrokerAdapter):
    """Compatibility adapter fixed to Alpaca's paper endpoint."""

    def __init__(self, *, api_key: str, secret_key: str, client: object | None = None) -> None:
        """Construct a paper-only broker adapter.

        Args:
            api_key: Alpaca paper key.
            secret_key: Matching paper secret.
            client: Injected deterministic test client.
        """
        super().__init__(api_key=api_key, secret_key=secret_key, paper=True, client=client)
