from __future__ import annotations

import hashlib
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.models import AccountRecord, AuditLogRecord, SessionRecord, UserRecord

SESSION_COOKIE = "qe_session"
CSRF_COOKIE = "qe_csrf"


@dataclass(frozen=True, slots=True)
class AuthenticatedUser:
    id: str
    email: str
    role: str


@dataclass(frozen=True, slots=True)
class IssuedSession:
    token: str
    csrf_token: str
    expires_at: datetime
    user: AuthenticatedUser


class AuthenticationError(ValueError):
    pass


class AuthService:
    def __init__(self, factory: sessionmaker[Session], ttl_hours: int) -> None:
        self.factory = factory
        self.ttl_hours = ttl_hours
        self.passwords = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=4)

    @staticmethod
    def _digest(value: str) -> str:
        return hashlib.sha256(value.encode()).hexdigest()

    @staticmethod
    def _user(record: UserRecord) -> AuthenticatedUser:
        return AuthenticatedUser(record.id, record.email, record.role)

    def has_users(self) -> bool:
        with self.factory() as session:
            return bool(session.scalar(select(func.count()).select_from(UserRecord)))

    def bootstrap_admin(self, email: str, password: str) -> AuthenticatedUser:
        normalized = email.strip().lower()
        with self.factory.begin() as session:
            if session.scalar(select(func.count()).select_from(UserRecord)):
                raise AuthenticationError("Administrator has already been provisioned")
            user = UserRecord(
                email=normalized, password_hash=self.passwords.hash(password), role="ADMIN"
            )
            session.add(user)
            session.flush()
            session.add(AccountRecord(user_id=user.id, environment="SIMULATION"))
            session.add(AuditLogRecord(user_id=user.id, event_type="auth.admin_bootstrapped"))
            return self._user(user)

    def login(self, email: str, password: str) -> IssuedSession:
        normalized = email.strip().lower()
        with self.factory.begin() as session:
            user = session.scalar(select(UserRecord).where(UserRecord.email == normalized))
            if user is None or not user.is_active:
                raise AuthenticationError("Invalid email or password")
            try:
                self.passwords.verify(user.password_hash, password)
            except (VerifyMismatchError, InvalidHashError) as exc:
                raise AuthenticationError("Invalid email or password") from exc
            if self.passwords.check_needs_rehash(user.password_hash):
                user.password_hash = self.passwords.hash(password)
            token = secrets.token_urlsafe(48)
            csrf = secrets.token_urlsafe(32)
            expires = datetime.now(UTC) + timedelta(hours=self.ttl_hours)
            session.add(
                SessionRecord(
                    user_id=user.id,
                    token_hash=self._digest(token),
                    csrf_hash=self._digest(csrf),
                    expires_at=expires,
                )
            )
            session.add(AuditLogRecord(user_id=user.id, event_type="auth.login"))
            return IssuedSession(token, csrf, expires, self._user(user))

    def authenticate(self, token: str | None) -> AuthenticatedUser | None:
        if not token:
            return None
        now = datetime.now(UTC)
        with self.factory() as session:
            record = session.scalar(
                select(SessionRecord).where(
                    SessionRecord.token_hash == self._digest(token),
                    SessionRecord.revoked_at.is_(None),
                )
            )
            if record is None:
                return None
            expires = record.expires_at
            if expires.tzinfo is None:
                expires = expires.replace(tzinfo=UTC)
            if expires <= now or not record.user.is_active:
                return None
            return self._user(record.user)

    def validate_csrf(self, token: str | None, csrf: str | None) -> bool:
        if not token or not csrf:
            return False
        with self.factory() as session:
            record = session.scalar(
                select(SessionRecord).where(
                    SessionRecord.token_hash == self._digest(token),
                    SessionRecord.revoked_at.is_(None),
                )
            )
            return record is not None and secrets.compare_digest(
                record.csrf_hash, self._digest(csrf)
            )

    def logout(self, token: str | None, user_id: str) -> None:
        if not token:
            return
        with self.factory.begin() as session:
            record = session.scalar(
                select(SessionRecord).where(
                    SessionRecord.token_hash == self._digest(token),
                    SessionRecord.user_id == user_id,
                )
            )
            if record is not None and record.revoked_at is None:
                record.revoked_at = datetime.now(UTC)
                session.add(AuditLogRecord(user_id=user_id, event_type="auth.logout"))
