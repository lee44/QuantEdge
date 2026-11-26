from datetime import UTC, datetime, timedelta
from dataclasses import dataclass
from threading import Lock

@dataclass(frozen=True, slots=True)
class Lease:
    key: str
    owner: str
    expires_at: datetime

class InMemoryBotLock:
    """Local fallback for simulation; production deployments should use Redis SET NX."""
    def __init__(self) -> None: self._leases: dict[str, Lease] = {}; self._lock = Lock()
    def acquire(self, key: str, owner: str, ttl_seconds: int = 30) -> bool:
        now = datetime.now(UTC)
        with self._lock:
            current = self._leases.get(key)
            if current and current.expires_at > now and current.owner != owner: return False
            self._leases[key] = Lease(key, owner, now + timedelta(seconds=ttl_seconds)); return True
    def renew(self, key: str, owner: str, ttl_seconds: int = 30) -> bool:
        with self._lock:
            current = self._leases.get(key)
            if not current or current.owner != owner: return False
            self._leases[key] = Lease(key, owner, datetime.now(UTC) + timedelta(seconds=ttl_seconds)); return True
    def release(self, key: str, owner: str) -> bool:
        with self._lock:
            if self._leases.get(key, None) and self._leases[key].owner == owner: del self._leases[key]; return True
            return False
