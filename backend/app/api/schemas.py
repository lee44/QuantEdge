from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field, model_validator

from app.domain import OrderStatus, OrderType, Side


class OrderCreate(BaseModel):
    symbol: str = Field(min_length=1, max_length=10, pattern=r"^[A-Za-z.]+$")
    side: Side
    quantity: Decimal = Field(gt=0, decimal_places=6)
    order_type: OrderType = OrderType.MARKET
    limit_price: Decimal | None = Field(default=None, gt=0, decimal_places=4)

    @model_validator(mode="after")
    def validate_limit(self) -> "OrderCreate":
        if self.order_type is OrderType.LIMIT and self.limit_price is None:
            raise ValueError("limit_price is required for LIMIT orders")
        return self


class OrderRead(BaseModel):
    id: str
    client_order_id: str
    broker_order_id: str | None
    symbol: str
    side: Side
    quantity: Decimal
    order_type: OrderType
    limit_price: Decimal | None
    status: OrderStatus
    filled_quantity: Decimal
    filled_average_price: Decimal | None
    rejection_reason: str | None
    created_at: datetime


class OrderSubmission(BaseModel):
    order: OrderRead
    risk_approved: bool
    risk_reasons: list[str]
    duplicate: bool


class QuoteRead(BaseModel):
    symbol: str
    bid: Decimal
    ask: Decimal
    last: Decimal
    timestamp: datetime
    source: str


class BarRead(BaseModel):
    symbol: str
    timestamp: datetime
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: int
    source: str


class DiscoverPriceRow(BaseModel):
    symbol: str
    price: float
    change_percent: float
    volume: int | None
    reason: str
    as_of: datetime


class DiscoverArticle(BaseModel):
    headline: str
    url: str
    source: str
    published_at: datetime


class DiscoverNewsRow(BaseModel):
    symbol: str
    article_count: int
    reason: str
    as_of: datetime
    articles: list[DiscoverArticle]


class DiscoverRead(BaseModel):
    source: Literal["ALPACA"]
    as_of: datetime
    rising_today: list[DiscoverPriceRow]
    upward_trend: list[DiscoverPriceRow]
    in_news: list[DiscoverNewsRow]
    errors: dict[str, str]

class WatchlistItem(BaseModel):
    model_config = {"from_attributes": True}
    symbol: str
    created_at: datetime

class WatchlistUpdate(BaseModel):
    symbol: str = Field(min_length=1, max_length=10, pattern=r"^[A-Za-z.]+$")


class PositionRead(BaseModel):
    symbol: str
    quantity: Decimal
    average_entry_price: Decimal
    market_price: Decimal
    market_value: Decimal
    unrealized_pl: Decimal


class AccountRead(BaseModel):
    trading_mode: str
    cash: Decimal
    equity: Decimal
    buying_power: Decimal
    positions: list[PositionRead]
    data_source: str


class KillSwitchUpdate(BaseModel):
    active: bool
    acknowledgment: str = Field(min_length=3, max_length=200)


class StrategyDraft(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    symbol: str = Field(min_length=1, max_length=10, pattern=r"^[A-Za-z.]+$")
    fast_period: int = Field(ge=2, le=100)
    slow_period: int = Field(ge=3, le=365)
    quantity: Decimal = Field(gt=0, decimal_places=6)

    @model_validator(mode="after")
    def periods_are_ordered(self) -> "StrategyDraft":
        if self.fast_period >= self.slow_period:
            raise ValueError("fast_period must be less than slow_period")
        return self

class BotCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    bot_type: Literal["DAY_TRADING", "LONG_TERM"] = "DAY_TRADING"
    strategy_id: Literal["ema-trend", "sma-crossover", "fear-rebound", "long-dip-buy", "scheduled-investing"] = "ema-trend"
    symbol: str = Field(min_length=1, max_length=10, pattern=r"^[A-Za-z.]+$")
    fast_period: int = Field(default=5, ge=2, le=100)
    slow_period: int = Field(default=20, ge=3, le=365)
    quantity: Decimal = Field(default=Decimal("1"), gt=0, decimal_places=6)
    drop_percent: Decimal = Field(default=Decimal("2"), gt=0, le=50)
    investment_amount: Decimal = Field(default=Decimal("100"), gt=0, decimal_places=2)
    frequency_count: int = Field(default=1, ge=1, le=365)
    frequency_unit: Literal["hours", "days", "weeks", "months"] = "weeks"

    @model_validator(mode="after")
    def periods_are_ordered(self) -> "BotCreate":
        """Validate strategy compatibility, periods, and scheduled cadence.

        Returns:
            Validated bot creation request.
        """
        day_strategies = {"ema-trend", "sma-crossover", "fear-rebound"}
        long_strategies = {"long-dip-buy", "scheduled-investing"}
        if self.strategy_id not in (day_strategies if self.bot_type == "DAY_TRADING" else long_strategies):
            raise ValueError("strategy_id is not supported for this bot type")
        if self.fast_period >= self.slow_period:
            raise ValueError("fast_period must be less than slow_period")
        if self.strategy_id == "scheduled-investing" and self.frequency_unit not in {"weeks", "months"}:
            raise ValueError("scheduled investing supports weekly or monthly purchases")
        return self

class BotRead(BaseModel):
    id: str
    name: str
    strategy_id: str
    bot_type: Literal["DAY_TRADING", "LONG_TERM"]
    symbol: str
    parameters: dict[str, object]
    environment: str
    status: str
    last_state: str | None
    last_error: str | None
    last_heartbeat_at: datetime | None
    created_at: datetime
    updated_at: datetime


class BotActivityRead(BaseModel):
    id: str
    event_type: str
    detail: str | None
    created_at: datetime
