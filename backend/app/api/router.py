from datetime import UTC, datetime
from decimal import Decimal
from typing import cast

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status

from app.api.auth import csrf_protected, current_user, require_roles
from app.core.config import get_settings
from app.api.schemas import (
    AccountRead,
    BarRead,
    KillSwitchUpdate,
    OrderCreate,
    OrderRead,
    OrderSubmission,
    PositionRead,
    QuoteRead,
    WatchlistItem, WatchlistUpdate,
)
from pydantic import BaseModel, Field

class RiskProfileUpdate(BaseModel):
    max_order_notional: Decimal = Field(gt=0)
    max_position_percent: Decimal = Field(gt=0, le=100)
    max_order_quantity: Decimal = Field(gt=0)
from app.domain import MONEY
from app.services.auth import AuthenticatedUser
from app.services.trading import TradingService

router = APIRouter()
settings = get_settings()

@router.put("/admin/users/{user_id}/risk-profile")
async def set_risk_profile(user_id: str, payload: RiskProfileUpdate, request: Request, _admin: AuthenticatedUser = Depends(require_roles("ADMIN")), _csrf: None = Depends(csrf_protected)) -> dict[str, str]:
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
async def assets(
    request: Request, _user: AuthenticatedUser = Depends(current_user)
) -> dict[str, list[str]]:
    return {"symbols": request.app.state.market_data.symbols()}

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


@router.get("/quotes/{symbol}", response_model=QuoteRead)
async def quote(
    symbol: str, request: Request, _user: AuthenticatedUser = Depends(current_user)
) -> object:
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
                unrealized_pl=((price - position.average_entry_price) * position.quantity).quantize(
                    MONEY
                ),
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


@router.post("/orders", response_model=OrderSubmission, status_code=status.HTTP_201_CREATED)
async def submit_order(
    payload: OrderCreate,
    request: Request,
    idempotency_key: str = Header(min_length=8, max_length=128),
    user: AuthenticatedUser = Depends(require_roles("ADMIN", "TRADER")),
    _csrf: None = Depends(csrf_protected),
) -> OrderSubmission:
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
    request.app.state.trading.set_kill_switch(user.id, payload.active)
    await request.app.state.events.publish({"type": "risk.kill_switch", "active": payload.active})
    return {"active": payload.active, "mode": "SIMULATION"}
