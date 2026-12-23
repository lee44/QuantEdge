from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator
from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

DEFAULT_MARKET_DATA_PATH = Path(__file__).resolve().parents[3] / "market_data" / "stocks_bars_1m.parquet"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=Path(__file__).resolve().parents[2] / ".env",
        extra="ignore",
    )

    app_name: str = "QuantEdge AI"
    app_env: Literal["development", "test", "staging", "production"] = "development"
    trading_mode: Literal["simulation", "paper", "live"] = "simulation"
    live_trading_enabled: bool = True
    cors_origins: list[str] | str = ["http://localhost:3000"]
    log_level: str = "INFO"
    database_url: str = f"sqlite:///{(Path(__file__).resolve().parents[2] / 'quantedge.db').as_posix()}"
    session_cookie_secure: bool = False
    session_ttl_hours: int = Field(default=12, gt=0, le=168)
    bootstrap_admin_email: str | None = None
    bootstrap_admin_password: str | None = None
    max_order_notional: int = Field(default=25_000, gt=0)
    max_position_percent: int = Field(default=25, gt=0, le=100)
    max_order_quantity: int = Field(default=10_000, gt=0)
    quote_max_age_seconds: int = Field(default=30, gt=0)
    redis_url: str | None = None
    alpaca_api_key: str | None = None
    alpaca_secret_key: str | None = None
    kronos_source_dir: str | None = None
    openai_api_key: SecretStr | None = None
    tauric_api_key: SecretStr | None = None
    credential_encryption_key: SecretStr | None = None
    tradingagents_openai_model: str = "openai/gpt-4.1"
    tradingagents_ollama_model: str | None = None
    tradingagents_ollama_base_url: str = "http://localhost:11434/v1"
    tradingagents_lm_studio_model: str | None = None
    tradingagents_lm_studio_base_url: str = "http://localhost:1234/v1"
    huggingface_market_data_path: str | None = str(DEFAULT_MARKET_DATA_PATH)

    @field_validator("cors_origins", mode="before")
    @classmethod
    def parse_origins(cls, value: object) -> object:
        if isinstance(value, str) and not value.startswith("["):
            return [part.strip() for part in value.split(",") if part.strip()]
        return value

    def model_post_init(self, __context: object) -> None:
        """Validate deployment settings without activating connected trading.

        Args:
            __context: Pydantic initialization context.
        """
        if self.app_env == "production" and self.trading_mode == "simulation":
            # Production simulation deployments are valid and useful.
            return
        if self.app_env == "production" and not self.session_cookie_secure:
            raise ValueError("Production requires SESSION_COOKIE_SECURE=true")


@lru_cache
def get_settings() -> Settings:
    return Settings()
