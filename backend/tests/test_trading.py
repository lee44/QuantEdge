from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import app, fastapi_app, settings
from app.domain import Bar
from app.indicators import atr, ema, rsi, sma
from app.strategies.rules import evaluate_rule
from app.strategies.contracts import StrategyContext
from workers.locks import InMemoryBotLock


@pytest.fixture(autouse=True)
def force_simulation_mode() -> None:
    settings.trading_mode = "simulation"
    settings.redis_url = None


@pytest.fixture
def client(tmp_path: Path):  # type: ignore[no-untyped-def]
    settings.database_url = f"sqlite:///{(tmp_path / 'test.db').as_posix()}"
    with TestClient(app) as test_client:
        credentials = {"email": "owner@example.com", "password": "correct-horse-battery-staple"}
        provisioned = test_client.post("/api/v1/auth/bootstrap", json=credentials)
        assert provisioned.status_code == 201
        logged_in = test_client.post("/api/v1/auth/login", json=credentials)
        assert logged_in.status_code == 200
        test_client.headers["X-CSRF-Token"] = test_client.cookies["qe_csrf"]
        yield test_client


def test_protected_endpoint_requires_authentication(tmp_path: Path) -> None:
    settings.database_url = f"sqlite:///{(tmp_path / 'anonymous.db').as_posix()}"
    with TestClient(app) as anonymous:
        assert anonymous.get("/api/v1/account").status_code == 401


def test_historical_bars_are_deterministic_and_end_at_quote(client: TestClient) -> None:
    first = client.get("/api/v1/bars/AAPL?limit=30")
    second = client.get("/api/v1/bars/aapl?limit=30")
    quote = client.get("/api/v1/quotes/AAPL")
    assert first.status_code == 200
    assert first.json() == second.json()
    assert len(first.json()) == 30
    assert first.json()[-1]["close"] == quote.json()["last"]
    assert all(
        Decimal(bar["low"]) <= Decimal(bar["open"]) <= Decimal(bar["high"])
        and Decimal(bar["low"]) <= Decimal(bar["close"]) <= Decimal(bar["high"])
        and bar["volume"] > 0
        for bar in first.json()
    )


def test_historical_bars_validate_symbol_and_limit(client: TestClient) -> None:
    assert client.get("/api/v1/bars/UNKNOWN").status_code == 404
    assert client.get("/api/v1/bars/AAPL?limit=1").status_code == 422

def test_watchlist_is_persistent_and_user_scoped(client: TestClient) -> None:
    added = client.post("/api/v1/watchlist", json={"symbol": "aapl"})
    assert added.status_code == 201
    assert added.json()["symbol"] == "AAPL"
    assert client.get("/api/v1/watchlist").json()[0]["symbol"] == "AAPL"
    assert client.post("/api/v1/watchlist", json={"symbol": "AAPL"}).status_code == 409
    assert client.delete("/api/v1/watchlist/AAPL").status_code == 204
    assert client.get("/api/v1/watchlist").json() == []


def test_phase5_screener_and_advisory_are_read_only(client: TestClient) -> None:
    response = client.get("/api/v1/screener")
    assert response.status_code == 200
    assert {item["symbol"] for item in response.json()} == {"AAPL", "MSFT", "NVDA", "SPY", "TSLA"}
    analysis = client.get("/api/v1/advisory/AAPL")
    assert analysis.status_code == 200
    assert analysis.json()["analysis"]["action"] in {"watch", "research_buy", "research_sell"}
    assert "does not place" in analysis.json()["analysis"]["disclaimer"]


def test_strategy_builder_rejects_invalid_periods_and_returns_proposal_only(client: TestClient) -> None:
    invalid = client.post("/api/v1/strategies/draft", json={"name": "bad", "symbol": "AAPL", "fast_period": 20, "slow_period": 10, "quantity": "1"})
    assert invalid.status_code == 422
    draft = client.post("/api/v1/strategies/draft", json={"name": "Trend", "symbol": "aapl", "fast_period": 5, "slow_period": 20, "quantity": "2"})
    assert draft.status_code == 200
    assert draft.json()["execution"] == "proposal_only"


def test_phase5_audit_notifications_and_performance_are_available(client: TestClient) -> None:
    """Verify activity endpoints and the removed simulated news route.

    Args:
        client: Authenticated test client.
    """
    assert client.get("/api/v1/news").status_code == 404
    assert client.get("/api/v1/notifications").status_code == 200
    assert client.get("/api/v1/audit").status_code == 200
    performance = client.get("/api/v1/performance")
    assert performance.status_code == 200
    assert performance.json()["starting_equity"] == "100000.00000000"
    assert client.get("/api/v1/audit?limit=0").status_code == 422


def test_lan_frontend_origin_passes_cors_preflight(tmp_path: Path) -> None:
    settings.database_url = f"sqlite:///{(tmp_path / 'cors.db').as_posix()}"
    with TestClient(app) as test_client:
        response = test_client.options(
            "/api/v1/auth/bootstrap",
            headers={
                "Origin": "http://192.168.1.9:3000",
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "content-type",
            },
        )
        assert response.status_code == 200
        assert response.headers["access-control-allow-origin"] == "http://192.168.1.9:3000"


def test_unexpected_error_retains_cors_headers(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    settings.database_url = f"sqlite:///{(tmp_path / 'cors-error.db').as_posix()}"
    with TestClient(app, raise_server_exceptions=False) as test_client:
        def fail_authentication(_token: str | None) -> None:
            raise RuntimeError("unexpected authentication failure")

        monkeypatch.setattr(fastapi_app.state.auth, "authenticate", fail_authentication)
        response = test_client.get(
            "/api/v1/auth/me", headers={"Origin": "http://localhost:3000", "Cookie": "qe_session=stale"}
        )

        assert response.status_code == 500
        assert response.headers["access-control-allow-origin"] == "http://localhost:3000"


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
    assert Decimal(account["positions"][0]["quantity"]) == Decimal("10")


def test_order_submission_requires_csrf(client: TestClient) -> None:
    csrf = client.headers.pop("X-CSRF-Token")
    response = client.post(
        "/api/v1/orders",
        headers={"Idempotency-Key": "no-csrf-0001"},
        json={"symbol": "AAPL", "side": "BUY", "quantity": "1", "order_type": "MARKET"},
    )
    client.headers["X-CSRF-Token"] = csrf
    assert response.status_code == 403


def test_public_orders_cannot_forge_bot_idempotency_keys(client: TestClient) -> None:
    """A user order cannot impersonate a bot fill or establish bot ownership.

    Args:
        client: Authenticated simulation API client.

    Returns:
        None.
    """
    response = client.post(
        "/api/v1/orders",
        headers={"Idempotency-Key": "bot:forged:20261210:entry"},
        json={"symbol": "AAPL", "side": "BUY", "quantity": "1", "order_type": "MARKET"},
    )
    assert response.status_code == 422
    assert client.get("/api/v1/orders").json() == []


def test_idempotency_key_cannot_be_reused_for_different_order(client: TestClient) -> None:
    headers = {"Idempotency-Key": "same-key-0001"}
    first = client.post(
        "/api/v1/orders",
        json={"symbol": "AAPL", "side": "BUY", "quantity": "1", "order_type": "MARKET"},
        headers=headers,
    )
    second = client.post(
        "/api/v1/orders",
        json={"symbol": "AAPL", "side": "BUY", "quantity": "2", "order_type": "MARKET"},
        headers=headers,
    )
    assert first.status_code == 201
    assert second.status_code == 409
    assert "different order" in second.json()["detail"]


def test_kill_switch_blocks_order(client: TestClient) -> None:
    response = client.put(
        "/api/v1/risk/kill-switch", json={"active": True, "acknowledgment": "test"}
    )
    assert response.status_code == 200
    order = client.post(
        "/api/v1/orders",
        headers={"Idempotency-Key": "blocked-0001"},
        json={"symbol": "MSFT", "side": "BUY", "quantity": "1", "order_type": "MARKET"},
    )
    assert order.json()["order"]["status"] == "RISK_REJECTED"
    assert "kill switch" in order.json()["risk_reasons"][0]


def test_risk_rejects_concentrated_position(client: TestClient) -> None:
    response = client.post(
        "/api/v1/orders",
        headers={"Idempotency-Key": "large-buy-001"},
        json={"symbol": "NVDA", "side": "BUY", "quantity": "200", "order_type": "MARKET"},
    )
    assert response.json()["risk_approved"] is False
    assert any(
        "notional" in reason or "concentration" in reason
        for reason in response.json()["risk_reasons"]
    )


def test_limit_order_can_be_canceled(client: TestClient) -> None:
    created = client.post(
        "/api/v1/orders",
        headers={"Idempotency-Key": "limit-000001"},
        json={
            "symbol": "SPY",
            "side": "BUY",
            "quantity": "1",
            "order_type": "LIMIT",
            "limit_price": "500",
        },
    ).json()["order"]
    assert created["status"] == "ACCEPTED"
    canceled = client.post(f"/api/v1/orders/{created['id']}/cancel")
    assert canceled.status_code == 200
    assert canceled.json()["status"] == "CANCELED"


def test_money_is_decimal() -> None:
    assert Decimal("0.1") + Decimal("0.2") == Decimal("0.3")

def test_indicators_are_decimal_safe_and_bounded() -> None:
    bars = [Bar("AAPL", datetime(2024, 1, index + 1, tzinfo=UTC), Decimal(index), Decimal(index + 2), Decimal(index), Decimal(index + 1), 100) for index in range(1, 30)]
    assert sma(bars, 5) == Decimal("28")
    assert ema(bars, 5) is not None
    assert rsi(bars, 5) == Decimal("100")
    assert atr(bars, 5) is not None

def test_json_rule_is_allowlisted_and_produces_proposal() -> None:
    bars = tuple(Bar("AAPL", datetime(2024, 1, index + 1, tzinfo=UTC), Decimal(index), Decimal(index + 2), Decimal(index), Decimal(index + 1), 100) for index in range(1, 30))
    proposal = evaluate_rule({"action": "BUY", "quantity": "2", "indicator": {"name": "sma", "period": 5}, "operator": "gt", "threshold": "20"}, bars)
    assert proposal is not None and proposal.quantity == Decimal("2")
    with pytest.raises(ValueError): evaluate_rule({"action": "BUY", "quantity": "1", "indicator": {"name": "__import__", "period": 5}}, bars)

def test_bot_lock_prevents_duplicate_owner() -> None:
    lock = InMemoryBotLock()
    assert lock.acquire("bot:x", "worker-a")
    assert not lock.acquire("bot:x", "worker-b")
    assert lock.renew("bot:x", "worker-a")
    assert lock.release("bot:x", "worker-a")


def test_state_survives_application_restart(tmp_path: Path) -> None:
    settings.database_url = f"sqlite:///{(tmp_path / 'persistent.db').as_posix()}"
    credentials = {"email": "owner@example.com", "password": "correct-horse-battery-staple"}
    with TestClient(app) as first:
        first.post("/api/v1/auth/bootstrap", json=credentials)
        first.post("/api/v1/auth/login", json=credentials)
        first.headers["X-CSRF-Token"] = first.cookies["qe_csrf"]
        response = first.post(
            "/api/v1/orders",
            headers={"Idempotency-Key": "persistent-0001"},
            json={"symbol": "AAPL", "side": "BUY", "quantity": "1", "order_type": "MARKET"},
        )
        assert response.status_code == 201
    with TestClient(app) as second:
        assert second.post("/api/v1/auth/login", json=credentials).status_code == 200
        account = second.get("/api/v1/account").json()
        assert account["positions"][0]["symbol"] == "AAPL"
