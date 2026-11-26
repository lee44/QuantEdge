from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from app.main import app


@pytest.fixture
def client():  # type: ignore[no-untyped-def]
    with TestClient(app) as test_client:
        yield test_client


def test_buy_updates_account_and_is_idempotent(client: TestClient) -> None:
    payload = {"symbol": "AAPL", "side": "BUY", "quantity": "10", "order_type": "MARKET"}
    headers = {"Idempotency-Key": "test-buy-0001"}
    first = client.post("/api/v1/orders", json=payload, headers=headers)
    second = client.post("/api/v1/orders", json=payload, headers=headers)
    assert first.status_code == 201
    assert first.json()["order"]["status"] == "FILLED"
    assert second.json()["duplicate"] is True
    assert second.json()["order"]["id"] == first.json()["order"]["id"]
    account = client.get("/api/v1/account").json()
    assert account["cash"] == "97717.80"
    assert account["positions"][0]["quantity"] == "10"


def test_idempotency_key_cannot_be_reused_for_different_order(client: TestClient) -> None:
    headers = {"Idempotency-Key": "same-key-0001"}
    first = client.post("/api/v1/orders", json={
        "symbol": "AAPL", "side": "BUY", "quantity": "1", "order_type": "MARKET"
    }, headers=headers)
    second = client.post("/api/v1/orders", json={
        "symbol": "AAPL", "side": "BUY", "quantity": "2", "order_type": "MARKET"
    }, headers=headers)
    assert first.status_code == 201
    assert second.status_code == 409
    assert "different order" in second.json()["detail"]


def test_kill_switch_blocks_order(client: TestClient) -> None:
    response = client.put("/api/v1/risk/kill-switch", json={"active": True, "acknowledgment": "test"})
    assert response.status_code == 200
    order = client.post("/api/v1/orders", headers={"Idempotency-Key": "blocked-0001"}, json={
        "symbol": "MSFT", "side": "BUY", "quantity": "1", "order_type": "MARKET"
    })
    assert order.json()["order"]["status"] == "RISK_REJECTED"
    assert "kill switch" in order.json()["risk_reasons"][0]


def test_risk_rejects_concentrated_position(client: TestClient) -> None:
    response = client.post("/api/v1/orders", headers={"Idempotency-Key": "large-buy-001"}, json={
        "symbol": "NVDA", "side": "BUY", "quantity": "200", "order_type": "MARKET"
    })
    assert response.json()["risk_approved"] is False
    assert any("notional" in reason or "concentration" in reason for reason in response.json()["risk_reasons"])


def test_limit_order_can_be_canceled(client: TestClient) -> None:
    created = client.post("/api/v1/orders", headers={"Idempotency-Key": "limit-000001"}, json={
        "symbol": "SPY", "side": "BUY", "quantity": "1", "order_type": "LIMIT", "limit_price": "500"
    }).json()["order"]
    assert created["status"] == "ACCEPTED"
    canceled = client.post(f"/api/v1/orders/{created['id']}/cancel")
    assert canceled.status_code == 200
    assert canceled.json()["status"] == "CANCELED"


def test_money_is_decimal() -> None:
    assert Decimal("0.1") + Decimal("0.2") == Decimal("0.3")

