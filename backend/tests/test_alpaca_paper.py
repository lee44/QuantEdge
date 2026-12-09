from decimal import Decimal
from datetime import UTC, datetime
from types import SimpleNamespace

from app.brokers.alpaca_paper import AlpacaPaperAdapter
from app.domain import Order, OrderStatus, OrderType, Side


class FakeClient:
    def __init__(self):
        self.submitted = None
        self.result = SimpleNamespace(id="alpaca-1", status="accepted", filled_qty="0", filled_avg_price=None)

    def submit_order(self, *, request):
        self.submitted = request
        return SimpleNamespace(id="alpaca-1")

    def get_order_by_id(self, order_id):
        assert order_id == "alpaca-1"
        return self.result

    def cancel_order_by_id(self, order_id):
        assert order_id == "alpaca-1"

    def get_orders(self, *, filter):
        assert str(filter.status).lower().endswith("all")
        return [SimpleNamespace(
            id="alpaca-1", client_order_id="external-1", symbol="AAPL",
            side="buy", qty="2", notional=None, type="market", status="filled",
            filled_qty="2", filled_avg_price="123.45",
            submitted_at=datetime(2026, 1, 1, tzinfo=UTC), created_at=None,
        )]


def test_paper_adapter_submits_with_client_id_and_maps_status():
    fake = FakeClient()
    adapter = AlpacaPaperAdapter(api_key="key", secret_key="secret", client=fake)
    order = Order("AAPL", Side.BUY, Decimal("2"), OrderType.MARKET, "idem-1234")
    assert adapter.submit(order, idempotency_key="idem-1234") == "alpaca-1"
    assert fake.submitted.client_order_id == order.client_order_id
    assert adapter.status("alpaca-1").status is OrderStatus.SUBMITTED
    fake.result = SimpleNamespace(id="alpaca-1", status="filled", filled_qty="2", filled_avg_price="123.45")
    filled = adapter.status("alpaca-1")
    assert filled.status is OrderStatus.FILLED
    assert filled.quantity == Decimal("2")
    assert filled.price == Decimal("123.45")


def test_paper_adapter_reads_account_order_history():
    """Broker history includes orders placed outside QuantEdge."""
    adapter = AlpacaPaperAdapter(api_key="key", secret_key="secret", client=FakeClient())
    history = adapter.order_history()
    assert history[0]["client_order_id"] == "external-1"
    assert history[0]["status"] == "FILLED"
