import json
import re
from asyncio import gather, to_thread
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Literal, cast

from app.api.auth import csrf_protected, current_user, require_roles
from app.api.schemas import AccountRead, BarRead, BotCreate, BotRead, DiscoverRead, KillSwitchUpdate, OrderCreate, OrderRead, OrderSubmission, PositionRead, QuoteRead, StrategyDraft, WatchlistItem, WatchlistUpdate
from app.core.config import get_settings
from app.domain import MONEY
from app.phase5 import advisory, summarize_symbol
from app.services.auth import AuthenticatedUser
from app.services.alpaca_assets import get_alpaca_asset, search_alpaca_assets
from app.services.alpaca_market import alpaca_bars, alpaca_hourly_bars, alpaca_intraday_bars, alpaca_snapshot
from app.services.discover import cached_discover
from app.services.kronos_forecast import (
    MODEL_ID,
    TOKENIZER_ID,
    KronosInferenceError,
    KronosUnavailable,
    alpaca_future_hours,
    alpaca_future_sessions,
    run_forecast,
)
from app.services.trading import TradingService
from app.services.research_jobs import create_job, execute_job, expire_stale_jobs, job_view
from app.models import PortfolioResearchJobRecord, ResearchJobRecord
from fastapi import APIRouter, BackgroundTasks, Depends, Header, HTTPException, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import select


class RiskProfileUpdate(BaseModel):
    max_order_notional: Decimal = Field(gt=0)
    max_position_percent: Decimal = Field(gt=0, le=100)
    max_order_quantity: Decimal = Field(gt=0)


class TradingAgentsRequest(BaseModel):
    symbol: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9.\-]{0,19}$")
    analysis_date: date = Field(default_factory=lambda: datetime.now(UTC).date())
    provider: Literal["openai", "tauric", "ollama", "lm_studio"]
    include_position: bool = False


class KronosBarRead(BaseModel):
    t: datetime
    o: float
    h: float
    low: float = Field(alias="l")
    c: float
    v: float


class KronosForecastRead(BaseModel):
    symbol: str
    source: Literal["ALPACA_IEX"]
    model: str
    tokenizer: str
    generated_at: datetime
    input_end: datetime
    interval: Literal["1d", "1h"]
    bars: list[KronosBarRead]


router = APIRouter()
settings = get_settings()


def _bot_read(record) -> BotRead:
    """Serialize a persisted bot, including legacy day trading records.

    Args:
        record: Database bot record.

    Returns:
        API representation of the bot.
    """
    parameters = json.loads(record.parameters_json)
    return BotRead(
        id=record.id,
        name=record.name,
        strategy_id=record.strategy_id,
        symbol=record.symbol,
        parameters=parameters,
        bot_type=parameters.get("bot_type", "DAY_TRADING"),
        environment=record.environment,
        status=record.status,
        last_state=record.last_state,
        last_error=record.last_error,
        last_heartbeat_at=record.last_heartbeat_at,
        created_at=record.created_at,
        updated_at=record.updated_at,
    )


@router.get("/bots", response_model=list[BotRead])
async def bots(request: Request, user: AuthenticatedUser = Depends(current_user)) -> list[BotRead]:
    return [_bot_read(item) for item in request.app.state.trading.repository.list_bots(user.id) if item.environment == request.app.state.trading.environment]


@router.post("/bots", response_model=BotRead, status_code=status.HTTP_201_CREATED)
async def create_bot(payload: BotCreate, request: Request, user: AuthenticatedUser = Depends(require_roles("ADMIN", "TRADER")), _csrf: None = Depends(csrf_protected)) -> BotRead:
    if request.app.state.trading.environment not in {"SIMULATION", "PAPER"}:
        raise HTTPException(status_code=409, detail="Trading bots require simulation or Alpaca paper mode")
    try:
        if request.app.state.trading.environment == "PAPER":
            request.app.state.market_data.get_quote(payload.symbol, require_fresh=False)
        else:
            request.app.state.market_data.get_quote(payload.symbol)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    record = request.app.state.trading.repository.create_bot(
        user.id, payload.name, payload.strategy_id, payload.symbol, {"bot_type": payload.bot_type, "fast_period": payload.fast_period, "slow_period": payload.slow_period, "quantity": str(payload.quantity), "drop_percent": str(payload.drop_percent), "investment_amount": str(payload.investment_amount), "frequency_count": payload.frequency_count, "frequency_unit": payload.frequency_unit}
    )
    return _bot_read(record)


@router.post("/bots/{bot_id}/{action}", response_model=BotRead)
async def change_bot(bot_id: str, action: str, request: Request, user: AuthenticatedUser = Depends(require_roles("ADMIN", "TRADER")), _csrf: None = Depends(csrf_protected)) -> BotRead:
    if action not in {"start", "stop"}:
        raise HTTPException(status_code=404, detail="Unknown bot action")
    record = request.app.state.trading.repository.set_bot_status(user.id, bot_id, "RUNNING" if action == "start" else "STOPPED")
    if record is None:
        raise HTTPException(status_code=404, detail="Bot not found")
    return _bot_read(record)


@router.put("/admin/users/{user_id}/risk-profile")
async def set_risk_profile(
    user_id: str, payload: RiskProfileUpdate, request: Request, _admin: AuthenticatedUser = Depends(require_roles("ADMIN")), _csrf: None = Depends(csrf_protected)
) -> dict[str, str]:
    request.app.state.trading.repository.set_risk_profile(user_id, (payload.max_order_notional, payload.max_position_percent, payload.max_order_quantity))
    return {"status": "updated", "user_id": user_id}


@router.get("/health/live")
async def live() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/health/ready")
async def ready() -> dict[str, str]:
    mode = getattr(settings, "trading_mode", "simulation")
    return {"status": "ready", "broker": mode, "market_data": "simulation"}


@router.get("/assets")
async def assets(request: Request, _user: AuthenticatedUser = Depends(current_user)) -> dict[str, list[str]]:
    """Assets.

    Args:
    request: The request value.
    _user: The  user value.

    Returns:
    The resulting value.
    """
    return {"symbols": request.app.state.market_data.symbols()}


@router.get("/assets/search")
async def search_assets(q: str, _user: AuthenticatedUser = Depends(current_user)) -> dict[str, list[dict[str, str]]]:
    """Search Alpaca's active equity catalog without exposing credentials.

    Args:
        q: Ticker or company-name search text.
        _user: Authenticated user required to access the catalog.

    Returns:
        Matching symbols and names from Alpaca.
    """
    if not q.strip():
        return {"assets": []}
    if not settings.alpaca_api_key or not settings.alpaca_secret_key:
        raise HTTPException(status_code=503, detail="Alpaca credentials are required for ticker search")
    try:
        matches = await to_thread(search_alpaca_assets, q.strip(), settings.alpaca_api_key, settings.alpaca_secret_key)
    except (OSError, ValueError, KeyError) as exc:
        raise HTTPException(status_code=502, detail="Alpaca ticker search is unavailable") from exc
    return {"assets": matches}


@router.get("/discover", response_model=DiscoverRead)
async def discover(_user: AuthenticatedUser = Depends(current_user)) -> dict[str, object]:
    """Discover provider-sourced stock movement, trends, and news attention.

    Args:
        _user: Authenticated user required to access discovery.

    Returns:
        Three independently available Alpaca discovery sections.
    """
    if not settings.alpaca_api_key or not settings.alpaca_secret_key:
        raise HTTPException(status_code=503, detail="Alpaca credentials are required for Discover")
    bucket = int(datetime.now(UTC).timestamp()) // 300
    return await to_thread(cached_discover, settings.alpaca_api_key, settings.alpaca_secret_key, bucket)


@router.get("/assets/{symbol}/market")
async def asset_market(symbol: str, _user: AuthenticatedUser = Depends(current_user)) -> dict[str, object]:
    """Load Alpaca market data for a selected ticker.

    Args:
        symbol: Ticker selected from Alpaca suggestions.
        _user: Authenticated user required to access the data.

    Returns:
        Market data with its Alpaca source.
    """
    normalized = symbol.upper()
    if not re.fullmatch(r"[A-Z0-9.\-]{1,16}", normalized):
        raise HTTPException(status_code=422, detail="Invalid ticker symbol")
    if not settings.alpaca_api_key or not settings.alpaca_secret_key:
        raise HTTPException(status_code=503, detail="Alpaca credentials are required for market data")
    try:
        asset, snapshot, bars = await gather(
            to_thread(get_alpaca_asset, normalized, settings.alpaca_api_key, settings.alpaca_secret_key),
            to_thread(alpaca_snapshot, normalized, settings.alpaca_api_key, settings.alpaca_secret_key),
            to_thread(alpaca_bars, normalized, settings.alpaca_api_key, settings.alpaca_secret_key),
        )
    except (OSError, ValueError, KeyError) as exc:
        raise HTTPException(status_code=502, detail="Alpaca market data is unavailable") from exc
    return {
        "symbol": normalized,
        "source": "ALPACA_IEX",
        "asset": asset,
        "snapshot": snapshot,
        "bars": bars,
    }


@router.get("/assets/{symbol}/market/intraday")
async def asset_intraday_bars(
    symbol: str,
    period: Literal["today", "7d"],
    _user: AuthenticatedUser = Depends(current_user),
) -> dict[str, object]:
    """Load short-period Alpaca IEX bars for a selected Markets ticker.

    Args:
        symbol: Ticker selected from Alpaca suggestions.
        period: Today or trailing seven days.
        _user: Authenticated user required to access the data.

    Returns:
        Period, source, and chronological intraday bars.
    """
    normalized = symbol.upper()
    if not re.fullmatch(r"[A-Z0-9.\-]{1,16}", normalized):
        raise HTTPException(status_code=422, detail="Invalid ticker symbol")
    if not settings.alpaca_api_key or not settings.alpaca_secret_key:
        raise HTTPException(status_code=503, detail="Alpaca credentials are required for market data")
    try:
        bars = await to_thread(
            alpaca_intraday_bars, normalized, period, settings.alpaca_api_key, settings.alpaca_secret_key
        )
    except (OSError, ValueError, KeyError) as exc:
        raise HTTPException(status_code=502, detail="Alpaca intraday data is unavailable") from exc
    return {"symbol": normalized, "period": period, "source": "ALPACA_IEX", "bars": bars}


@router.get("/assets/{symbol}/market/forecast", response_model=KronosForecastRead)
async def asset_market_forecast(
    symbol: str,
    steps: int = Query(default=5, ge=1, le=30),
    interval: Literal["1d", "1h"] = "1d",
    _user: AuthenticatedUser = Depends(current_user),
) -> dict[str, object]:
    """Generate an on-demand Kronos forecast from Alpaca IEX bars.

    Args:
        symbol: Validated selected Markets ticker.
        steps: Number of future US equity sessions or hours.
        interval: Daily or hourly bar cadence.
        _user: Authenticated user required to request inference.

    Returns:
        Forecast candles and explicit source and model metadata.
    """
    normalized = symbol.upper()
    if not re.fullmatch(r"[A-Z0-9.\-]{1,16}", normalized):
        raise HTTPException(status_code=422, detail="Invalid ticker symbol")
    if not settings.kronos_source_dir:
        raise HTTPException(status_code=503, detail="Kronos source is not configured")
    if not settings.alpaca_api_key or not settings.alpaca_secret_key:
        raise HTTPException(status_code=503, detail="Alpaca credentials are required for Kronos forecasts")
    try:
        history = await to_thread(
            alpaca_hourly_bars if interval == "1h" else alpaca_bars,
            normalized, settings.alpaca_api_key, settings.alpaca_secret_key,
        )
        if len(history) < 32:
            raise HTTPException(status_code=422, detail=f"At least 32 Alpaca IEX {'hourly' if interval == '1h' else 'daily'} bars are required")
        input_end = datetime.fromisoformat(str(history[-1]["t"]).replace("Z", "+00:00")).astimezone(UTC)
        if interval == "1h":
            future = await to_thread(alpaca_future_hours, input_end, steps, settings.alpaca_api_key, settings.alpaca_secret_key)
        else:
            future = await to_thread(alpaca_future_sessions, input_end.date(), steps, settings.alpaca_api_key, settings.alpaca_secret_key)
        predicted = await to_thread(run_forecast, history, future, settings.kronos_source_dir, interval)
    except HTTPException:
        raise
    except KronosUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except KronosInferenceError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise HTTPException(status_code=502, detail="Alpaca forecast inputs are unavailable") from exc
    return {
        "symbol": normalized,
        "source": "ALPACA_IEX",
        "model": MODEL_ID,
        "tokenizer": TOKENIZER_ID,
        "generated_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        "input_end": input_end.isoformat().replace("+00:00", "Z"),
        "interval": interval,
        "bars": predicted,
    }


@router.get("/watchlist", response_model=list[WatchlistItem])
async def watchlist(request: Request, user: AuthenticatedUser = Depends(current_user)) -> list[object]:
    return request.app.state.trading.repository.list_watchlist(user.id)


@router.post("/watchlist", response_model=WatchlistItem, status_code=status.HTTP_201_CREATED)
async def add_watchlist(payload: WatchlistUpdate, request: Request, user: AuthenticatedUser = Depends(current_user), _csrf: None = Depends(csrf_protected)) -> object:
    try:
        request.app.state.market_data.get_quote(payload.symbol)
        return request.app.state.trading.repository.add_watchlist(user.id, payload.symbol)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.delete("/watchlist/{symbol}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_watchlist(symbol: str, request: Request, user: AuthenticatedUser = Depends(current_user), _csrf: None = Depends(csrf_protected)) -> None:
    request.app.state.trading.repository.remove_watchlist(user.id, symbol)


@router.get("/screener")
async def screener(request: Request, _user: AuthenticatedUser = Depends(current_user)) -> list[dict[str, object]]:
    """Summarize symbols with available quotes and recent bars.

    Args:
        request: Current HTTP request containing the market data provider.
        _user: Authenticated user required to access the screener.

    Returns:
        Screener rows sorted by percentage change.
    """
    results: list[dict[str, object]] = []
    for symbol in request.app.state.market_data.symbols():
        try:
            quote = request.app.state.market_data.get_quote(symbol)
            bars = request.app.state.market_data.get_bars(symbol, 30)
        except (KeyError, ValueError):
            # Historical archive symbols may lack a simulated quote or enough bars.
            continue
        results.append(summarize_symbol(symbol, bars, quote.last))
    return sorted(results, key=lambda item: item["change_percent"], reverse=True)


@router.post("/strategies/draft")
async def draft_strategy(payload: StrategyDraft, _user: AuthenticatedUser = Depends(current_user)) -> dict[str, object]:
    return {
        "name": payload.name,
        "symbol": payload.symbol.upper(),
        "kind": "ema_trend",
        "parameters": {"fast_period": payload.fast_period, "slow_period": payload.slow_period, "quantity": payload.quantity},
        "execution": "proposal_only",
        "description": "Generates a signal proposal when the fast average crosses the slow average; execution remains a separate risk-gated action.",
    }


@router.get("/advisory/{symbol}")
async def advisory_analysis(symbol: str, request: Request, _user: AuthenticatedUser = Depends(current_user)) -> dict[str, object]:
    try:
        quote = request.app.state.market_data.get_quote(symbol)
        summary = summarize_symbol(quote.symbol, request.app.state.market_data.get_bars(quote.symbol, 30), quote.last)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"analysis": advisory(summary), "metrics": summary}


@router.post("/research/tradingagents", status_code=202)
async def tradingagents_report(payload: TradingAgentsRequest, request: Request, background_tasks: BackgroundTasks, _user: AuthenticatedUser = Depends(current_user), _csrf: None = Depends(csrf_protected)) -> dict[str, object]:
    """Queue authenticated TradingAgents research and return immediately.

    Args:
        payload: Validated ticker and date.
        request: FastAPI request with server settings.
        background_tasks: Work scheduled after the HTTP response.
        _user: Authenticated user.
        _csrf: CSRF validation dependency.

    Returns:
        Persisted job metadata for polling and later retrieval.
    """
    research_settings = request.app.state.settings
    symbol = payload.symbol.upper()
    position_context = None
    if payload.include_position:
        account_state = request.app.state.trading.account(_user.id)
        position = account_state.positions.get(symbol)
        if position is None:
            raise HTTPException(status_code=409, detail="Position is no longer open; refresh Portfolio")
        quote = request.app.state.market_data.get_quote(symbol)
        position_context = {
            "positions": [{"ticker": symbol, "quantity": str(position.quantity),
                           "average_price": str(position.average_entry_price)}],
            "cash": str(account_state.cash), "currency": "USD",
            "unrealized_pl": str(((quote.last - position.average_entry_price) * position.quantity).quantize(MONEY)),
            "quote_source": quote.source, "captured_at": datetime.now(UTC).isoformat(),
        }
    record, created = create_job(request.app.state.session_factory, _user.id, symbol,
                                 payload.analysis_date, payload.provider,
                                 PortfolioResearchJobRecord if payload.include_position else ResearchJobRecord)
    if payload.include_position and not created:
        raise HTTPException(status_code=409, detail="Research is already in progress for this symbol and provider")
    if created:
        arguments = (
            symbol, payload.analysis_date, payload.provider, _user.id,
            research_settings.openai_api_key.get_secret_value() if research_settings.openai_api_key else None,
            research_settings.tauric_api_key.get_secret_value() if research_settings.tauric_api_key else None,
            research_settings.tradingagents_openai_model,
            research_settings.tradingagents_ollama_model,
            research_settings.tradingagents_ollama_base_url,
            research_settings.tradingagents_lm_studio_model,
            research_settings.tradingagents_lm_studio_base_url,
            position_context,
        )
        background_tasks.add_task(execute_job, request.app.state.session_factory, record.id, arguments,
                                  PortfolioResearchJobRecord if payload.include_position else ResearchJobRecord)
    return job_view(record)


@router.get("/research/tradingagents")
async def list_tradingagents_reports(request: Request, symbol: str | None = Query(default=None, pattern=r"^[A-Za-z0-9][A-Za-z0-9.\-]{0,19}$"), user: AuthenticatedUser = Depends(current_user), include_position: bool = False) -> list[dict[str, object]]:
    """List recent research jobs for the authenticated user.

    Args:
        request: FastAPI request with the session factory.
        symbol: Optional ticker filter.
        user: Authenticated account owner.
        include_position: Read Portfolio research instead of Markets research.

    Returns:
        Up to twenty newest job summaries.
    """
    factory = request.app.state.session_factory
    model = PortfolioResearchJobRecord if include_position else ResearchJobRecord
    expire_stale_jobs(factory, user.id, model)
    with factory() as session:
        query = select(model).where(model.user_id == user.id)
        if symbol:
            query = query.where(model.symbol == symbol.upper())
        records = session.scalars(query.order_by(model.created_at.desc()).limit(20)).all()
        return [job_view(record) for record in records]


@router.get("/research/tradingagents/{job_id}")
async def get_tradingagents_report(job_id: str, request: Request, user: AuthenticatedUser = Depends(current_user), include_position: bool = False) -> dict[str, object]:
    """Return one user's job status and its report once complete.

    Args:
        job_id: Persisted research job ID.
        request: FastAPI request with the session factory.
        user: Authenticated account owner.
        include_position: Read Portfolio research instead of Markets research.

    Returns:
        Job metadata and optional completed report.
    """
    factory = request.app.state.session_factory
    model = PortfolioResearchJobRecord if include_position else ResearchJobRecord
    expire_stale_jobs(factory, user.id, model)
    with factory() as session:
        record = session.scalar(select(model).where(model.id == job_id, model.user_id == user.id))
        if record is None:
            raise HTTPException(status_code=404, detail="Research job not found")
        return job_view(record, include_report=True)


@router.get("/notifications")
async def notifications(request: Request, user: AuthenticatedUser = Depends(current_user)) -> list[dict[str, object]]:
    events = request.app.state.trading.repository.list_audit_events(user.id, 20)
    return [{"id": event.id, "type": event.event_type, "message": f"{event.event_type}: {event.detail or 'recorded'}", "created_at": event.created_at, "read": False} for event in events]


@router.get("/audit")
async def audit(request: Request, user: AuthenticatedUser = Depends(current_user), limit: int = 100) -> list[dict[str, object]]:
    if not 1 <= limit <= 200:
        raise HTTPException(status_code=422, detail="limit must be between 1 and 200")
    events = request.app.state.trading.repository.list_audit_events(user.id, limit)
    return [{"id": event.id, "event_type": event.event_type, "resource_id": event.resource_id, "detail": event.detail, "created_at": event.created_at} for event in events]


@router.get("/performance")
async def performance(request: Request, user: AuthenticatedUser = Depends(current_user)) -> dict[str, object]:
    snapshots = request.app.state.trading.repository.list_portfolio_snapshots(user.id)
    account = request.app.state.trading.account(user.id)
    starting = account.starting_equity
    current = account.cash + sum((position.market_value(request.app.state.market_data.get_quote(position.symbol).last) for position in account.positions.values()), Decimal("0"))
    return {
        "starting_equity": starting,
        "current_equity": current.quantize(MONEY),
        "return_percent": ((current - starting) / starting * Decimal("100")).quantize(Decimal("0.01")) if starting else Decimal("0"),
        "snapshots": [{"created_at": item.created_at, "equity": item.equity} for item in snapshots],
    }


@router.get("/quotes/{symbol}", response_model=QuoteRead)
async def quote(symbol: str, request: Request, _user: AuthenticatedUser = Depends(current_user)) -> object:
    """Quote.

    Args:
    symbol: The symbol value.
    request: The request value.
    _user: The  user value.

    Returns:
    The resulting value.
    """
    try:
        cached = await request.app.state.quote_cache.get(symbol)
        if cached is not None:
            quote, cached_at = cached
            if (datetime.now(UTC) - cached_at).total_seconds() <= request.app.state.quote_cache.max_age_seconds:
                return quote
        return (await request.app.state.quote_cache.put(request.app.state.market_data.get_quote(symbol)))[0]
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/bars/{symbol}", response_model=list[BarRead])
async def bars(
    symbol: str,
    request: Request,
    limit: int = 30,
    _user: AuthenticatedUser = Depends(current_user),
) -> list[object]:
    """Bars.

    Args:
    symbol: The symbol value.
    request: The request value.
    limit: The limit value.
    _user: The  user value.

    Returns:
    The resulting value.
    """
    if not 2 <= limit <= 365:
        raise HTTPException(status_code=422, detail="limit must be between 2 and 365")
    try:
        return list(request.app.state.market_data.get_bars(symbol, limit))
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/account", response_model=AccountRead)
async def account(request: Request, user: AuthenticatedUser = Depends(current_user)) -> AccountRead:
    service = request.app.state.trading
    broker_account = service.account(user.id)
    positions = []
    positions_value = Decimal("0")
    for position in broker_account.positions.values():
        if service.environment == "PAPER":
            price = request.app.state.market_data.get_quote(position.symbol, require_fresh=False).last
        else:
            price = request.app.state.market_data.get_quote(position.symbol).last
        value = position.market_value(price)
        positions_value += value
        positions.append(
            PositionRead(
                symbol=position.symbol,
                quantity=position.quantity,
                average_entry_price=position.average_entry_price,
                market_price=price,
                market_value=value,
                unrealized_pl=((price - position.average_entry_price) * position.quantity).quantize(MONEY),
            )
        )
    equity = (broker_account.cash + positions_value).quantize(MONEY)
    return AccountRead(
        trading_mode=request.app.state.trading.environment,
        cash=broker_account.cash.quantize(MONEY),
        equity=equity,
        buying_power=broker_account.cash.quantize(MONEY),
        positions=positions,
        data_source="SIMULATED" if request.app.state.trading.environment == "SIMULATION" else "ALPACA_PAPER",
    )


@router.get("/orders", response_model=list[OrderRead])
async def orders(request: Request, user: AuthenticatedUser = Depends(current_user)) -> list[object]:
    service = cast(TradingService, request.app.state.trading)
    return list(service.orders(user.id))


@router.get("/orders/paper-history")
async def paper_order_history(request: Request, _user: AuthenticatedUser = Depends(current_user)) -> list[dict[str, str | None]]:
    """Return the configured Alpaca paper account's order history.

    Args:
        request: The current HTTP request.
        _user: The authenticated user.

    Returns:
        Orders reported by the paper broker.
    """
    service = cast(TradingService, request.app.state.trading)
    if service.environment != "PAPER":
        raise HTTPException(status_code=409, detail="Alpaca paper history requires paper mode")
    try:
        return await to_thread(service.paper_order_history)
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Unable to load Alpaca paper order history") from exc


@router.post("/orders", response_model=OrderSubmission, status_code=status.HTTP_201_CREATED)
async def submit_order(
    payload: OrderCreate,
    request: Request,
    idempotency_key: str = Header(min_length=8, max_length=128),
    user: AuthenticatedUser = Depends(require_roles("ADMIN", "TRADER")),
    _csrf: None = Depends(csrf_protected),
) -> OrderSubmission:
    """Submit order.

    Args:
    payload: The payload value.
    request: The request value.
    idempotency_key: The idempotency key value.
    user: The user value.
    _csrf: The  csrf value.

    Returns:
    The resulting value.
    """
    try:
        order, decision, duplicate = await request.app.state.trading.submit_order(
            symbol=payload.symbol,
            side=payload.side,
            quantity=payload.quantity,
            order_type=payload.order_type,
            idempotency_key=idempotency_key,
            limit_price=payload.limit_price,
            user_id=user.id,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return OrderSubmission(
        order=OrderRead.model_validate(order, from_attributes=True),
        risk_approved=decision.approved,
        risk_reasons=list(decision.reasons),
        duplicate=duplicate,
    )


@router.post("/orders/{order_id}/cancel", response_model=OrderRead)
async def cancel_order(
    order_id: str,
    request: Request,
    user: AuthenticatedUser = Depends(require_roles("ADMIN", "TRADER")),
    _csrf: None = Depends(csrf_protected),
) -> object:
    """Cancel order.

    Args:
    order_id: The order id value.
    request: The request value.
    user: The user value.
    _csrf: The  csrf value.

    Returns:
    The resulting value.
    """
    try:
        return await request.app.state.trading.cancel_order(order_id, user.id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Order not found") from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.put("/risk/kill-switch")
async def kill_switch(
    payload: KillSwitchUpdate,
    request: Request,
    user: AuthenticatedUser = Depends(require_roles("ADMIN", "TRADER")),
    _csrf: None = Depends(csrf_protected),
) -> dict[str, object]:
    """Kill switch.

    Args:
    payload: The payload value.
    request: The request value.
    user: The user value.
    _csrf: The  csrf value.

    Returns:
    The resulting value.
    """
    request.app.state.trading.set_kill_switch(user.id, payload.active)
    await request.app.state.events.publish({"type": "risk.kill_switch", "active": payload.active})
    return {"active": payload.active, "mode": "SIMULATION"}
