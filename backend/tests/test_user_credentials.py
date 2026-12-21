"""User-owned integration credentials never cross account or response boundaries."""

from pathlib import Path
from importlib import import_module

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import select

from app.main import app, fastapi_app, settings
from app.models import UserCredentialRecord
from app.services.credentials import CredentialService, CredentialUnavailable


@pytest.fixture
def credential_client(tmp_path: Path):  # type: ignore[no-untyped-def]
    """Start a simulated API with an isolated database and encryption key.

    Args:
        tmp_path: Temporary directory fixture.

    Yields:
        Authenticated client and an isolated backend database path.
    """
    prior = (settings.database_url, settings.trading_mode, settings.redis_url, settings.credential_encryption_key)
    database = tmp_path / "credentials.db"
    settings.database_url = f"sqlite:///{database.as_posix()}"
    settings.trading_mode = "simulation"
    settings.redis_url = None
    settings.credential_encryption_key = SecretStr(Fernet.generate_key().decode())
    try:
        with TestClient(app) as client:
            identity = {"email": "owner@example.com", "password": "correct-horse-battery-staple"}
            assert client.post("/api/v1/auth/bootstrap", json=identity).status_code == 201
            assert client.post("/api/v1/auth/login", json=identity).status_code == 200
            client.headers["X-CSRF-Token"] = client.cookies["qe_csrf"]
            yield client, database
    finally:
        (settings.database_url, settings.trading_mode, settings.redis_url, settings.credential_encryption_key) = prior


def test_secret_is_encrypted_and_never_echoed(credential_client) -> None:  # type: ignore[no-untyped-def]
    """Save one key and verify ciphertext and response contain no plaintext.

    Args:
        credential_client: Isolated authenticated API fixture.
    """
    client, database = credential_client
    secret = "personal-market-secret-value"
    saved = client.put("/api/v1/credentials/alpaca_secret_key", json={"value": secret})
    assert saved.status_code == 200
    assert saved.json() == {"configured": True}
    assert secret not in saved.text
    status = client.get("/api/v1/credentials")
    assert status.status_code == 200
    assert status.headers["cache-control"] == "no-store"
    assert status.json()["alpaca_secret_key"] is True
    assert secret not in status.text
    with fastapi_app.state.session_factory() as session:
        record = session.scalar(select(UserCredentialRecord).where(UserCredentialRecord.name == "alpaca_secret_key"))
        assert record is not None
        assert record.ciphertext != secret
        assert secret not in record.ciphertext
    assert secret.encode() not in database.read_bytes()


def test_credentials_are_isolated_by_user_and_removable(credential_client) -> None:  # type: ignore[no-untyped-def]
    """One user's save and delete cannot change another user's credential.

    Args:
        credential_client: Isolated authenticated API fixture.
    """
    owner, _database = credential_client
    other_email = "other@example.com"
    assert owner.post("/api/v1/auth/users", json={"email": other_email, "password": "another-correct-password", "role": "TRADER"}).status_code == 201
    assert owner.put("/api/v1/credentials/openai_api_key", json={"value": "owner-key"}).status_code == 200
    other = TestClient(app)
    assert other.post("/api/v1/auth/login", json={"email": other_email, "password": "another-correct-password"}).status_code == 200
    other.headers["X-CSRF-Token"] = other.cookies["qe_csrf"]
    assert other.get("/api/v1/credentials").json()["openai_api_key"] is False
    assert other.put("/api/v1/credentials/openai_api_key", json={"value": "other-key"}).status_code == 200
    assert other.delete("/api/v1/credentials/openai_api_key").status_code == 204
    assert other.get("/api/v1/credentials").json()["openai_api_key"] is False
    assert owner.get("/api/v1/credentials").json()["openai_api_key"] is True
    owner_id = owner.get("/api/v1/auth/me").json()["id"]
    assert fastapi_app.state.credentials.get(owner_id, "openai_api_key") == "owner-key"


def test_research_provider_setting_round_trips_and_rejects_unknown_choice(credential_client) -> None:  # type: ignore[no-untyped-def]
    """Persist the selected research provider for authenticated requests.

    Args:
        credential_client: Isolated authenticated API fixture.
    """
    client, _database = credential_client
    assert client.put("/api/v1/credentials/research_provider", json={"value": "lm_studio"}).status_code == 200
    status = client.get("/api/v1/credentials").json()
    assert status["research_provider"] is True
    assert status["research_provider_value"] == "lm_studio"
    rejected = client.put("/api/v1/credentials/research_provider", json={"value": "tauric"})
    assert rejected.status_code == 422
    assert client.get("/api/v1/credentials").json()["research_provider_value"] == "lm_studio"


def test_ollama_lan_url_round_trips_and_rejects_public_hosts(credential_client) -> None:  # type: ignore[no-untyped-def]
    """Save a reachable LAN URL and keep research away from public endpoints.

    Args:
        credential_client: Isolated authenticated API fixture.
    """
    client, _database = credential_client
    saved = client.put("/api/v1/credentials/local_llm_host", json={"value": "http://192.168.1.111:11434"})
    assert saved.status_code == 200
    status = client.get("/api/v1/credentials").json()
    assert status["local_llm_host"] is True
    assert status["local_llm_host_value"] == "http://192.168.1.111:11434/v1"
    rejected = client.put("/api/v1/credentials/local_llm_host", json={"value": "http://8.8.8.8:11434"})
    assert rejected.status_code == 422
    assert client.get("/api/v1/credentials").json()["local_llm_host_value"] == "http://192.168.1.111:11434/v1"


def test_missing_encryption_key_fails_closed(credential_client) -> None:  # type: ignore[no-untyped-def]
    """Unavailable encryption leaves saved values untouched and unreadable.

    Args:
        credential_client: Isolated authenticated API fixture.
    """
    client, _database = credential_client
    assert client.put("/api/v1/credentials/openai_api_key", json={"value": "private-value"}).status_code == 200
    user_id = client.get("/api/v1/auth/me").json()["id"]
    service: CredentialService = fastapi_app.state.credentials
    original_key = service.encryption_key
    service.encryption_key = None
    try:
        assert client.get("/api/v1/credentials").json()["openai_api_key"] is True
        response = client.put("/api/v1/credentials/openai_api_key", json={"value": "replacement"})
        assert response.status_code == 503
        assert "private-value" not in response.text
        with pytest.raises(CredentialUnavailable):
            service.get(user_id, "openai_api_key")
    finally:
        service.encryption_key = original_key
    assert service.get(user_id, "openai_api_key") == "private-value"


def test_invalid_name_and_csrf_are_rejected(credential_client) -> None:  # type: ignore[no-untyped-def]
    """Reject arbitrary credential names and writes without a CSRF token.

    Args:
        credential_client: Isolated authenticated API fixture.
    """
    client, _database = credential_client
    assert client.put("/api/v1/credentials/auth_secret", json={"value": "nope"}).status_code == 422
    assert client.put("/api/v1/credentials/openai_api_key", json={"value": " "}).status_code == 422
    saved_token = client.headers.pop("X-CSRF-Token")
    try:
        assert client.put("/api/v1/credentials/openai_api_key", json={"value": "nope"}).status_code == 403
    finally:
        client.headers["X-CSRF-Token"] = saved_token


def test_market_search_uses_requesting_users_alpaca_pair(credential_client, monkeypatch: pytest.MonkeyPatch) -> None:  # type: ignore[no-untyped-def]
    """Pass only the signed-in user's market-data keys to Alpaca.

    Args:
        credential_client: Isolated authenticated API fixture.
        monkeypatch: Pytest patch fixture.
    """
    owner, _database = credential_client
    other_email = "market-other@example.com"
    assert owner.post("/api/v1/auth/users", json={"email": other_email, "password": "another-correct-password", "role": "VIEWER"}).status_code == 201
    other = TestClient(app)
    assert other.post("/api/v1/auth/login", json={"email": other_email, "password": "another-correct-password"}).status_code == 200
    assert owner.put("/api/v1/credentials/alpaca_api_key", json={"value": "owner-id"}).status_code == 200
    assert owner.put("/api/v1/credentials/alpaca_secret_key", json={"value": "owner-secret"}).status_code == 200
    assert other.get("/api/v1/assets/search?q=AA").status_code == 503
    other.headers["X-CSRF-Token"] = other.cookies["qe_csrf"]
    assert other.put("/api/v1/credentials/alpaca_api_key", json={"value": "other-id"}).status_code == 200
    assert other.put("/api/v1/credentials/alpaca_secret_key", json={"value": "other-secret"}).status_code == 200
    calls: list[tuple[str, str, str]] = []

    def fake_search(query: str, api_key: str, secret_key: str) -> list[dict[str, str]]:
        """Capture outbound credential selection without network access.

        Args:
            query: Search query.
            api_key: User's Alpaca API key.
            secret_key: User's Alpaca secret key.

        Returns:
            Empty suggestion list.
        """
        calls.append((query, api_key, secret_key))
        return []

    monkeypatch.setattr(import_module("app.api.router"), "search_alpaca_assets", fake_search)
    assert owner.get("/api/v1/assets/search?q=AA").status_code == 200
    assert other.get("/api/v1/assets/search?q=BB").status_code == 200
    assert calls == [("AA", "owner-id", "owner-secret"), ("BB", "other-id", "other-secret")]


def test_research_job_receives_only_requesting_users_openai_key(credential_client, monkeypatch: pytest.MonkeyPatch) -> None:  # type: ignore[no-untyped-def]
    """Carry the user's OpenAI key only into their own queued research job.

    Args:
        credential_client: Isolated authenticated API fixture.
        monkeypatch: Pytest patch fixture.
    """
    owner, _database = credential_client
    other_email = "research-other@example.com"
    assert owner.post("/api/v1/auth/users", json={"email": other_email, "password": "another-correct-password", "role": "VIEWER"}).status_code == 201
    other = TestClient(app)
    assert other.post("/api/v1/auth/login", json={"email": other_email, "password": "another-correct-password"}).status_code == 200
    other.headers["X-CSRF-Token"] = other.cookies["qe_csrf"]
    assert owner.put("/api/v1/credentials/openai_api_key", json={"value": "owner-openai"}).status_code == 200
    assert other.put("/api/v1/credentials/openai_api_key", json={"value": "other-openai"}).status_code == 200
    received: list[tuple[object, ...]] = []

    def capture_job(_factory: object, _job_id: str, arguments: tuple[object, ...], _table: object) -> None:
        """Capture queued arguments without launching a model subprocess.

        Args:
            _factory: Database session factory.
            _job_id: Persisted research job identifier.
            arguments: Research worker arguments.
            _table: Research job model.
        """
        received.append(arguments)

    monkeypatch.setattr(import_module("app.api.router"), "execute_job", capture_job)
    payload = {"symbol": "AAPL", "provider": "openai", "analysis_date": "2026-12-04"}
    assert owner.post("/api/v1/research/tradingagents", json=payload).status_code == 202
    assert other.post("/api/v1/research/tradingagents", json=payload).status_code == 202
    assert [args[4] for args in received] == ["owner-openai", "other-openai"]
