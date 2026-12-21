"""Settings must keep trading modes and broker credentials user scoped."""

from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.main import app, settings
from app.domain import Account, Quote


class DeterministicAccountBroker:
    """Broker test double bound to one user's selected account."""

    def __init__(self, account_id: str, environment: str) -> None:
        """Create an isolated broker identity.

        Args:
            account_id: Provider account identifier.
            environment: PAPER or LIVE.
        """
        self.id = account_id
        self.environment = environment
        self.submitted: list[str] = []

    def account_id(self) -> str:
        """Return the provider account ID.

        Returns:
            Account identifier.
        """
        return self.id

    def account(self) -> Account:
        """Return a deterministic account snapshot.

        Returns:
            Account with funds and no positions.
        """
        return Account()

    def quote(self, symbol: str) -> Quote:
        """Provide a deterministic fresh broker sourced quote.

        Args:
            symbol: Stock symbol.

        Returns:
            Quote for connected risk evaluation.
        """
        return Quote(symbol, Decimal("9.99"), Decimal("10"), Decimal("10"), datetime.now(UTC), "ALPACA_IEX")

    def open_order_count(self) -> int:
        """Report no external open orders.

        Returns:
            Open order count.
        """
        return 0

    def buying_power(self) -> Decimal:
        """Return deterministic available broker funds.

        Returns:
            Broker buying power.
        """
        return Decimal("100000")

    def submit(self, order, *, idempotency_key: str) -> str:  # type: ignore[no-untyped-def]
        """Record a deterministic connected submission.

        Args:
            order: Domain order sent to the broker.
            idempotency_key: HTTP idempotency key.

        Returns:
            Deterministic broker order identifier.
        """
        self.submitted.append(order.client_order_id)
        return f"{self.id}-{len(self.submitted)}"

    def order_history(self) -> list[dict[str, str | None]]:
        """Return this broker account's own history.

        Returns:
            Broker order list.
        """
        return [{"id": self.id, "client_order_id": None}]


@pytest.fixture
def environment_client(tmp_path: Path):  # type: ignore[no-untyped-def]
    """Start an isolated simulation server with encrypted credential storage.

    Args:
        tmp_path: Temporary directory fixture.

    Yields:
        Authenticated admin client.
    """
    prior = (settings.database_url, settings.trading_mode, settings.redis_url,
             settings.credential_encryption_key, settings.live_trading_enabled)
    settings.database_url = f"sqlite:///{(tmp_path / 'environments.db').as_posix()}"
    settings.trading_mode = "simulation"
    settings.redis_url = None
    settings.credential_encryption_key = SecretStr(Fernet.generate_key().decode())
    settings.live_trading_enabled = False
    try:
        with TestClient(app) as client:
            identity = {"email": "owner@example.com", "password": "correct-horse-battery-staple"}
            assert client.post("/api/v1/auth/bootstrap", json=identity).status_code == 201
            assert client.post("/api/v1/auth/login", json=identity).status_code == 200
            client.headers["X-CSRF-Token"] = client.cookies["qe_csrf"]
            yield client
    finally:
        (settings.database_url, settings.trading_mode, settings.redis_url,
         settings.credential_encryption_key, settings.live_trading_enabled) = prior


def test_environment_defaults_to_simulation_and_requires_authentication(environment_client: TestClient) -> None:
    """New users see simulation and anonymous callers cannot read mode state.

    Args:
        environment_client: Isolated authenticated API client.
    """
    status = environment_client.get("/api/v1/trading/environment")
    assert status.status_code == 200
    assert status.json()["selected"] == "SIMULATION"
    assert status.json()["paper_configured"] is False
    assert status.json()["live_configured"] is False
    assert status.json()["live_enabled"] is False
    assert status.json()["live_orders_enabled"] is False
    blocked = environment_client.put("/api/v1/trading/environment/live-trading", json={"enabled": True})
    assert blocked.status_code == 403
    with TestClient(app) as anonymous:
        assert anonymous.get("/api/v1/trading/environment").status_code == 401


def test_mode_change_requires_csrf_and_complete_credentials(environment_client: TestClient) -> None:
    """An incomplete broker pair cannot activate paper or live execution.

    Args:
        environment_client: Isolated authenticated API client.
    """
    token = environment_client.headers.pop("X-CSRF-Token")
    try:
        denied = environment_client.put("/api/v1/trading/environment", json={"environment": "PAPER"})
        assert denied.status_code == 403
    finally:
        environment_client.headers["X-CSRF-Token"] = token
    assert environment_client.put("/api/v1/trading/environment", json={"environment": "PAPER"}).status_code == 409
    assert environment_client.put("/api/v1/credentials/alpaca_paper_api_key", json={"value": "paper-id"}).status_code == 200
    assert environment_client.put("/api/v1/trading/environment", json={"environment": "PAPER"}).status_code == 409
    assert environment_client.get("/api/v1/trading/environment").json()["selected"] == "SIMULATION"


def test_live_mode_is_operator_gated(environment_client: TestClient) -> None:
    """User-saved live keys cannot bypass the server's live trading gate.

    Args:
        environment_client: Isolated authenticated API client.
    """
    assert environment_client.put("/api/v1/credentials/alpaca_live_api_key", json={"value": "live-id"}).status_code == 200
    assert environment_client.put("/api/v1/credentials/alpaca_live_secret_key", json={"value": "live-secret"}).status_code == 200
    denied = environment_client.put("/api/v1/trading/environment", json={"environment": "LIVE"})
    assert denied.status_code == 403
    assert environment_client.get("/api/v1/trading/environment").json()["selected"] == "SIMULATION"


def test_paper_status_reports_safe_verification_failure(
    environment_client: TestClient, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Expose a safe Paper failure without including broker exception details.

    Args:
        environment_client: Isolated authenticated API client.
        monkeypatch: Replaces external broker access.
    """
    client = environment_client
    assert client.put("/api/v1/credentials/alpaca_paper_api_key", json={"value": "paper-id"}).status_code == 200
    assert client.put("/api/v1/credentials/alpaca_paper_secret_key", json={"value": "paper-secret"}).status_code == 200

    def unavailable_broker(user_id: str, environment: str) -> DeterministicAccountBroker:
        """Simulate an Alpaca connection failure without leaking its details.

        Args:
            user_id: Authenticated user identifier.
            environment: Requested connected environment.

        Returns:
            Broker whose account lookup fails.
        """
        broker = DeterministicAccountBroker("paper-account", environment)
        def fail_account_id() -> str:
            """Simulate a provider failure.

            Returns:
                No identifier; this function always raises.
            """
            raise RuntimeError("private provider detail")
        broker.account_id = fail_account_id  # type: ignore[method-assign]
        return broker

    monkeypatch.setattr(app.app.state.trading_environments, "_broker", unavailable_broker)
    status = client.get("/api/v1/trading/environment")
    assert status.status_code == 200
    assert status.json()["paper_configured"] is True
    assert status.json()["paper_available"] is False
    assert status.json()["paper_reason"] == "Unable to verify the broker account"
    assert "private provider detail" not in str(status.json())


def test_broker_key_status_is_user_scoped(environment_client: TestClient) -> None:
    """One user's broker key status and mode are hidden from another user.

    Args:
        environment_client: Isolated authenticated admin client.
    """
    owner = environment_client
    assert owner.post("/api/v1/auth/users", json={"email": "trader@example.com", "password": "another-correct-password", "role": "TRADER"}).status_code == 201
    assert owner.put("/api/v1/credentials/alpaca_paper_api_key", json={"value": "owner-paper-id"}).status_code == 200
    other = TestClient(app)
    assert other.post("/api/v1/auth/login", json={"email": "trader@example.com", "password": "another-correct-password"}).status_code == 200
    other_status = other.get("/api/v1/trading/environment")
    assert other_status.status_code == 200
    assert other_status.json()["selected"] == "SIMULATION"
    assert other_status.json()["paper_configured"] is False
    assert owner.get("/api/v1/credentials").json()["alpaca_paper_api_key"] is True
    assert other.get("/api/v1/credentials").json()["alpaca_paper_api_key"] is False


def test_per_user_connected_selection_routes_orders_to_bound_accounts(
    environment_client: TestClient, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Paper and Live users see separate accounts and broker orders.

    Args:
        environment_client: Authenticated owner client with isolated database.
        monkeypatch: Replaces external broker access with deterministic accounts.
    """
    owner = environment_client
    assert owner.post("/api/v1/auth/users", json={"email": "trader@example.com", "password": "another-correct-password", "role": "TRADER"}).status_code == 201
    trader = TestClient(app)
    assert trader.post("/api/v1/auth/login", json={"email": "trader@example.com", "password": "another-correct-password"}).status_code == 200
    trader.headers["X-CSRF-Token"] = trader.cookies["qe_csrf"]
    service = app.app.state.trading_environments
    service.live_enabled = True
    brokers = {
        ("PAPER", "paper-key"): DeterministicAccountBroker("paper-account", "PAPER"),
        ("LIVE", "live-key"): DeterministicAccountBroker("live-account", "LIVE"),
    }

    def broker_for(user_id: str, environment: str) -> DeterministicAccountBroker:
        """Choose a broker by the user's saved key and selected environment.

        Args:
            user_id: Authenticated user identifier.
            environment: Requested connected environment.

        Returns:
            User's deterministic broker instance.
        """
        key = service.credentials.get(user_id, f"alpaca_{environment.lower()}_api_key")
        return brokers[(environment, key)]

    monkeypatch.setattr(service, "_broker", broker_for)
    for client, environment, key in ((owner, "PAPER", "paper-key"), (trader, "LIVE", "live-key")):
        assert client.put(f"/api/v1/credentials/alpaca_{environment.lower()}_api_key", json={"value": key}).status_code == 200
        assert client.put(f"/api/v1/credentials/alpaca_{environment.lower()}_secret_key", json={"value": "secret"}).status_code == 200
        selected = client.put("/api/v1/trading/environment", json={"environment": environment})
        assert selected.status_code == 200
        assert selected.json()["selected"] == environment
        assert client.get("/api/v1/account").json()["trading_mode"] == environment
        order = client.post("/api/v1/orders", headers={"Idempotency-Key": "same-idempotency-key"},
                            json={"symbol": "AAPL", "side": "BUY", "quantity": "1", "order_type": "MARKET"})
        assert order.status_code == 201
        assert order.json()["order"]["status"] == "SUBMITTED"
        assert client.get("/api/v1/orders/connected-history").json()[0]["id"] == brokers[(environment, key)].id
    assert len(brokers[("PAPER", "paper-key")].submitted) == 1
    assert len(brokers[("LIVE", "live-key")].submitted) == 1
    assert brokers[("PAPER", "paper-key")].submitted != brokers[("LIVE", "live-key")].submitted
    assert len(owner.get("/api/v1/orders").json()) == 1
    assert len(trader.get("/api/v1/orders").json()) == 1
    assert owner.put("/api/v1/risk/kill-switch", json={"active": True, "acknowledgment": "test"}).status_code == 200
    owner_order = owner.post("/api/v1/orders", headers={"Idempotency-Key": "owner-blocked-0001"},
                             json={"symbol": "AAPL", "side": "BUY", "quantity": "1", "order_type": "MARKET"})
    assert owner_order.json()["order"]["status"] == "RISK_REJECTED"
    trader_order = trader.post("/api/v1/orders", headers={"Idempotency-Key": "trader-allowed-0001"},
                               json={"symbol": "AAPL", "side": "BUY", "quantity": "1", "order_type": "MARKET"})
    assert trader_order.json()["order"]["status"] == "SUBMITTED"
    assert len(brokers[("PAPER", "paper-key")].submitted) == 1
    assert len(brokers[("LIVE", "live-key")].submitted) == 2

    brokers[("LIVE", "live-key")].id = "different-live-account"
    assert trader.get("/api/v1/account").status_code == 409
    denied = trader.post("/api/v1/orders", headers={"Idempotency-Key": "broker-changed-0001"},
                         json={"symbol": "AAPL", "side": "BUY", "quantity": "1", "order_type": "MARKET"})
    assert denied.status_code == 409
    assert len(brokers[("LIVE", "live-key")].submitted) == 2
