import asyncio
import json
from collections.abc import AsyncIterator
from datetime import UTC, datetime


class EventHub:
    def __init__(self, redis_url: str | None = None) -> None:
        self._redis = None
        self._redis_url = redis_url
        self._stream = "quantedge:events"
        self._sequence = 0
        self._history: list[dict[str, object]] = []
        self._subscribers: set[asyncio.Queue[dict[str, object]]] = set()

    async def publish(self, event: dict[str, object]) -> None:
        payload = dict(event)
        payload.setdefault("created_at", datetime.now(UTC).isoformat())
        if self._redis_url:
            from redis.asyncio import Redis
            if self._redis is None:
                self._redis = Redis.from_url(self._redis_url, decode_responses=True)
            try:
                await self._redis.xadd(self._stream, {"event": json.dumps(payload, default=str)}, maxlen=10000, approximate=True)
                return
            except Exception:
                self._redis = None
        self._sequence += 1
        payload["event_id"] = str(self._sequence)
        self._history.append(payload)
        for queue in self._subscribers.copy():
            if queue.full():
                queue.get_nowait()
            queue.put_nowait(payload)

    async def subscribe(self, last_event_id: str | None = None) -> AsyncIterator[dict[str, object]]:
        if self._redis_url:
            from redis.asyncio import Redis
            if self._redis is None:
                self._redis = Redis.from_url(self._redis_url, decode_responses=True)
            cursor = last_event_id or "0-0"
            while True:
                rows = await self._redis.xread({self._stream: cursor}, count=100, block=15000)
                if not rows:
                    yield {"type": "heartbeat", "created_at": datetime.now(UTC).isoformat()}
                for _, entries in rows:
                    for event_id, fields in entries:
                        cursor = event_id
                        payload = json.loads(fields["event"])
                        payload["event_id"] = event_id
                        yield payload
            return
        queue: asyncio.Queue[dict[str, object]] = asyncio.Queue(maxsize=100)
        self._subscribers.add(queue)
        try:
            if last_event_id and last_event_id.isdigit():
                for event in self._history:
                    if int(event["event_id"]) > int(last_event_id):
                        yield event
            while True:
                try:
                    yield await asyncio.wait_for(queue.get(), timeout=15)
                except asyncio.TimeoutError:
                    yield {"type": "heartbeat", "created_at": datetime.now(UTC).isoformat()}
        finally:
            self._subscribers.discard(queue)
