import asyncio
from collections.abc import Awaitable, Callable

async def run_periodic(interval_seconds: int, task: Callable[[], Awaitable[None]], stop: asyncio.Event) -> None:
    if interval_seconds <= 0: raise ValueError("interval must be positive")
    while not stop.is_set():
        await task()
        try: await asyncio.wait_for(stop.wait(), timeout=interval_seconds)
        except asyncio.TimeoutError: pass
