from __future__ import annotations
import json
from datetime import UTC, datetime
from decimal import Decimal
from app.domain import Quote

class QuoteCache:
    def __init__(self, redis_url: str | None, max_age_seconds: int) -> None:
        self.redis_url, self.max_age_seconds, self._redis = redis_url, max_age_seconds, None
        self._local: dict[str, tuple[Quote, datetime]] = {}

    async def get(self, symbol: str) -> tuple[Quote, datetime] | None:
        key = symbol.upper().strip()
        if self.redis_url:
            from redis.asyncio import Redis
            if self._redis is None: self._redis = Redis.from_url(self.redis_url, decode_responses=True)
            try:
                raw = await self._redis.get(f"quantedge:quote:{key}")
                if raw:
                    v = json.loads(raw)
                    return Quote(v["symbol"], Decimal(v["bid"]), Decimal(v["ask"]), Decimal(v["last"]), datetime.fromisoformat(v["timestamp"]), v["source"]), datetime.fromisoformat(v["cached_at"])
            except Exception: self._redis = None
        return self._local.get(key)

    async def put(self, quote: Quote) -> tuple[Quote, datetime]:
        cached_at = datetime.now(UTC)
        v = {"symbol": quote.symbol, "bid": str(quote.bid), "ask": str(quote.ask), "last": str(quote.last), "timestamp": quote.timestamp.isoformat(), "source": quote.source, "cached_at": cached_at.isoformat()}
        if self.redis_url:
            from redis.asyncio import Redis
            if self._redis is None: self._redis = Redis.from_url(self.redis_url, decode_responses=True)
            try: await self._redis.setex(f"quantedge:quote:{quote.symbol}", self.max_age_seconds, json.dumps(v))
            except Exception: self._redis = None
        self._local[quote.symbol] = (quote, cached_at)
        return quote, cached_at
