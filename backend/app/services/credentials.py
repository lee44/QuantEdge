"""Encrypted, user-scoped integration credentials."""

from __future__ import annotations

from ipaddress import ip_address, ip_network
from urllib.parse import urlsplit

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.database import session_scope
from app.models import UserCredentialRecord

CREDENTIAL_NAMES = frozenset({
    "alpaca_api_key", "alpaca_secret_key", "openai_api_key", "tauric_api_key",
    "alpaca_paper_api_key", "alpaca_paper_secret_key",
    "alpaca_live_api_key", "alpaca_live_secret_key",
    "alpaca_market_data_source", "local_llm_host", "local_llm_model",
    "ollama_model", "lm_studio_model",
    "research_provider",
})


def validate_local_llm_host(value: str) -> str:
    """Accept a loopback or private-LAN OpenAI-compatible model endpoint.

    Args:
        value: User-saved model base URL.

    Returns:
        Validated URL without a trailing slash.

    Raises:
        ValueError: The URL has an unsupported host or path.
    """
    try:
        parsed = urlsplit(value.strip())
        hostname = parsed.hostname
        port = parsed.port
    except ValueError as exc:
        raise ValueError("Local model endpoint is invalid") from exc
    if parsed.scheme != "http" or not hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ValueError("Local model endpoint must be a local HTTP URL")
    if parsed.path.rstrip("/") not in {"", "/v1"} or port == 0:
        raise ValueError("Local model endpoint must be the server root or end at /v1")
    if hostname not in {"localhost", "host.docker.internal"}:
        try:
            address = ip_address(hostname)
        except ValueError as exc:
            raise ValueError("Local model endpoint must use a loopback or private LAN address") from exc
        networks = (ip_network("127.0.0.0/8"), ip_network("10.0.0.0/8"),
                    ip_network("172.16.0.0/12"), ip_network("192.168.0.0/16"),
                    ip_network("::1/128"), ip_network("fc00::/7"))
        if not any(address in network for network in networks):
            raise ValueError("Local model endpoint must use a loopback or private LAN address")
    return value.strip().rstrip("/") + ("/v1" if parsed.path.rstrip("/") == "" else "")


class CredentialUnavailable(Exception):
    """Raised when stored credentials cannot be used securely."""


class CredentialService:
    """Persist secrets encrypted under an operator-managed Fernet key."""

    def __init__(self, factory: sessionmaker[Session], encryption_key: str | None) -> None:
        """Set the database factory and encryption key.

        Args:
            factory: Database session factory.
            encryption_key: Operator-managed Fernet key or None.
        """
        self.factory = factory
        self.encryption_key = encryption_key

    def _cipher(self) -> Fernet:
        """Build the cipher only when a secret is read or written.

        Returns:
            Fernet cipher for the configured encryption key.

        Raises:
            CredentialUnavailable: The key is absent or invalid.
        """
        if not self.encryption_key:
            raise CredentialUnavailable("Credential encryption is not configured")
        try:
            return Fernet(self.encryption_key.encode())
        except (ValueError, TypeError) as exc:
            raise CredentialUnavailable("Credential encryption key is invalid") from exc

    def status(self, user_id: str) -> dict[str, bool]:
        """Return presence flags without decrypting or exposing saved values.

        Args:
            user_id: Authenticated user identifier.

        Returns:
            Configured flag for each supported credential.
        """
        with session_scope(self.factory) as session:
            names = set(session.scalars(select(UserCredentialRecord.name).where(UserCredentialRecord.user_id == user_id)))
        return {name: name in names for name in sorted(CREDENTIAL_NAMES)}

    def get(self, user_id: str, name: str) -> str | None:
        """Decrypt one credential belonging to the authenticated user.

        Args:
            user_id: Authenticated user identifier.
            name: Allowlisted credential name.

        Returns:
            Secret value or None when unset.

        Raises:
            CredentialUnavailable: Encryption configuration or ciphertext is unusable.
        """
        if name not in CREDENTIAL_NAMES:
            raise ValueError("Unsupported credential name")
        with session_scope(self.factory) as session:
            record = session.scalar(select(UserCredentialRecord).where(UserCredentialRecord.user_id == user_id, UserCredentialRecord.name == name))
            if record is None:
                return None
            ciphertext = record.ciphertext
        try:
            return self._cipher().decrypt(ciphertext.encode()).decode()
        except (InvalidToken, UnicodeDecodeError) as exc:
            raise CredentialUnavailable("Stored credential cannot be decrypted") from exc

    def put(self, user_id: str, name: str, value: str) -> None:
        """Encrypt and replace one user's credential.

        Args:
            user_id: Authenticated user identifier.
            name: Allowlisted credential name.
            value: New nonempty secret value.
        """
        if name not in CREDENTIAL_NAMES:
            raise ValueError("Unsupported credential name")
        if not value or not value.strip():
            raise ValueError("Credential value cannot be empty")
        if len(value) > 4096:
            raise ValueError("Credential value must be 4096 characters or fewer")
        if name == "research_provider" and value not in {"openai", "ollama", "lm_studio"}:
            raise ValueError("Unsupported research provider")
        if name == "local_llm_host":
            value = validate_local_llm_host(value)
        ciphertext = self._cipher().encrypt(value.encode()).decode()
        with session_scope(self.factory) as session:
            record = session.scalar(select(UserCredentialRecord).where(UserCredentialRecord.user_id == user_id, UserCredentialRecord.name == name))
            if record is None:
                session.add(UserCredentialRecord(user_id=user_id, name=name, ciphertext=ciphertext))
            else:
                record.ciphertext = ciphertext

    def delete(self, user_id: str, name: str) -> None:
        """Remove one user's stored credential.

        Args:
            user_id: Authenticated user identifier.
            name: Allowlisted credential name.
        """
        if name not in CREDENTIAL_NAMES:
            raise ValueError("Unsupported credential name")
        with session_scope(self.factory) as session:
            record = session.scalar(select(UserCredentialRecord).where(UserCredentialRecord.user_id == user_id, UserCredentialRecord.name == name))
            if record is not None:
                session.delete(record)
