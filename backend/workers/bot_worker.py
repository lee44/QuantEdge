"""Run bot evaluation in a dedicated process without serving HTTP traffic."""

import asyncio

from app.main import fastapi_app, lifespan


async def run() -> None:
    """Run the configured FastAPI services and wait for shutdown.

    The process must set ``BOT_WORKER_ENABLED=true``. The lifespan initializes
    shared services and schedules bot work while leaving HTTP unserved.
    """
    async with lifespan(fastapi_app):
        task = getattr(fastapi_app.state, "bot_task", None)
        if task is None:
            raise RuntimeError("Set BOT_WORKER_ENABLED=true to start the bot worker")
        await task


if __name__ == "__main__":
    asyncio.run(run())
