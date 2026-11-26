from decimal import Decimal

from fastapi import APIRouter, Header, HTTPException, Request, status

from app.api.schemas import (
    AccountRead,
    KillSwitchUpdate,
    OrderCreate,
    OrderRead,
    OrderSubmission,
    PositionRead,
    QuoteRead,
)
from app.domain import MONEY

router = APIRouter()


@router.get("/health/live")
async def live() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/health/ready")
async def ready() -> dict[str, str]:
    return {"status": "ready", "broker": "simulation", "market_data": "simulation"}


@router.get("/assets")
async def assets(request: Request) -> dict[str, list[str]]:
    return {"symbols": request.app.state.market_data.symbols()}


@router.get("/quotes/{symbol}", response_model=QuoteRead)
async def quote(symbol: str, request: Request) -> object:
    try:
        return request.app.state.market_data.get_quote(symbol)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/account", response_model=AccountRead)
async def account(request: Request) -> AccountRead:
    service = request.app.state.trading
    broker_account = service.account()
    positions = []
    positions_value = Decimal("0")
    for position in broker_account.positions.values():
        price = request.app.state.market_data.get_quote(position.symbol).last
        value = position.market_value(price)
        positions_value += value
        positions.append(PositionRead(
            symbol=position.symbol,
            quantity=position.quantity,
            average_entry_price=position.average_entry_price,
            market_price=price,
            market_value=value,
            unrealized_pl=((price - position.average_entry_price) * position.quantity).quantize(MONEY),
        ))
    equity = (broker_account.cash + positions_value).quantize(MONEY)
    return AccountRead(trading_mode="SIMULATION", cash=broker_account.cash.quantize(MONEY),
                       equity=equity, buying_power=broker_account.cash.quantize(MONEY),
                       positions=positions, data_source="SIMULATED")


@router.get("/orders", response_model=list[OrderRead])
async def orders(request: Request) -> list[object]:
    return sorted(request.app.state.trading.orders.values(), key=lambda item: item.created_at, reverse=True)


@router.post("/orders", response_model=OrderSubmission, status_code=status.HTTP_201_CREATED)
async def submit_order(
    payload: OrderCreate,
    request: Request,
    idempotency_key: str = Header(min_length=8, max_length=128),
) -> OrderSubmission:
    try:
        order, decision, duplicate = await request.app.state.trading.submit_order(
            symbol=payload.symbol,
            side=payload.side,
            quantity=payload.quantity,
            order_type=payload.order_type,
            idempotency_key=idempotency_key,
            limit_price=payload.limit_price,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return OrderSubmission(order=OrderRead.model_validate(order, from_attributes=True),
                           risk_approved=decision.approved,
                           risk_reasons=list(decision.reasons), duplicate=duplicate)


@router.post("/orders/{order_id}/cancel", response_model=OrderRead)
async def cancel_order(order_id: str, request: Request) -> object:
    try:
        return await request.app.state.trading.cancel_order(order_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Order not found") from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.put("/risk/kill-switch")
async def kill_switch(payload: KillSwitchUpdate, request: Request) -> dict[str, object]:
    request.app.state.risk.kill_switch_active = payload.active
    await request.app.state.events.publish({"type": "risk.kill_switch", "active": payload.active})
    return {"active": payload.active, "mode": "SIMULATION"}

