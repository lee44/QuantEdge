"""Run bot evaluation in a dedicated process without serving HTTP traffic."""

import asyncio

from app.main import fastapi_app, lifespan


async def run() -> None:
    """Run the configured FastAPI services and wait for shutdown.

    The lifespan initializes shared services and schedules bot work while
    leaving HTTP unserved.
    """
    async with lifespan(fastapi_app):
        await fastapi_app.state.bot_task


if __name__ == "__main__":
    asyncio.run(run())
