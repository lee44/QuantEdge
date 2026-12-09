"""Connected broker modes fail closed until user-scoped execution is ready."""

import asyncio
from pathlib import Path

import pytest

from app.core.config import Settings
from app.main import fastapi_app, lifespan


@pytest.mark.parametrize("requested_mode", ["paper", "live"])
def test_legacy_connected_mode_starts_in_simulation(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, requested_mode: str
) -> None:
    """Keep startup usable without activating a shared connected broker.

    Args:
        monkeypatch: Replaces startup settings for this isolated test.
        tmp_path: Directory for the isolated test database.
        requested_mode: Legacy broker mode requested by configuration.
    """
    settings = Settings(
        trading_mode=requested_mode,
        database_url=f"sqlite:///{tmp_path / 'quantedge.db'}",
        huggingface_market_data_path=None,
        _env_file=None,
    )
    monkeypatch.setattr("app.main.get_settings", lambda: settings)

    async def start() -> None:
        """Start lifespan and inspect the effective trading environment."""
        async with lifespan(fastapi_app):
            assert fastapi_app.state.trading.environment == "SIMULATION"

    asyncio.run(start())
