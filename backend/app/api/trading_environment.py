"""Authenticated per-user trading environment settings."""

from asyncio import to_thread
from typing import Literal, cast

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel

from app.api.auth import csrf_protected, current_user, require_roles
from app.services.auth import AuthenticatedUser
from app.services.trading_environment import EnvironmentUnavailable, TradingEnvironmentService

router = APIRouter(prefix="/trading/environment", tags=["trading environment"])


class EnvironmentSelection(BaseModel):
    environment: Literal["SIMULATION", "PAPER", "LIVE"]


class LiveTradingToggle(BaseModel):
    enabled: bool


@router.get("")
async def environment_status(request: Request, response: Response,
                             user: AuthenticatedUser = Depends(current_user)) -> dict[str, object]:
    """Return the signed-in user's environment status.

    Args:
        request: Request carrying the environment service.
        response: Response used to prevent caching.
        user: Authenticated user.

    Returns:
        Credential readiness and selected environment without secret values.
    """
    response.headers["Cache-Control"] = "no-store"
    return await to_thread(cast(TradingEnvironmentService, request.app.state.trading_environments).status, user.id)


@router.put("")
async def select_environment(payload: EnvironmentSelection, request: Request,
                             response: Response, user: AuthenticatedUser = Depends(require_roles("ADMIN", "TRADER")),
                             _csrf: None = Depends(csrf_protected)) -> dict[str, object]:
    """Select an environment only when the backend path is ready.

    Args:
        payload: Requested environment.
        request: Request carrying the environment service.
        response: Response used to prevent caching.
        user: Authenticated user.
        _csrf: CSRF validation dependency.

    Returns:
        Updated environment status.
    """
    response.headers["Cache-Control"] = "no-store"
    try:
        return await to_thread(cast(TradingEnvironmentService, request.app.state.trading_environments).select, user.id, payload.environment)
    except EnvironmentUnavailable as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.put("/live-trading")
async def set_live_trading(payload: LiveTradingToggle, request: Request, response: Response,
                           user: AuthenticatedUser = Depends(require_roles("ADMIN", "TRADER")),
                           _csrf: None = Depends(csrf_protected)) -> dict[str, object]:
    """Toggle this user's live order submission gate.

    Args:
        payload: Requested live order state.
        request: Request carrying the environment service.
        response: Response used to prevent caching.
        user: Authenticated account owner.
        _csrf: CSRF validation dependency.

    Returns:
        Refreshed environment status.
    """
    response.headers["Cache-Control"] = "no-store"
    try:
        return await to_thread(cast(TradingEnvironmentService, request.app.state.trading_environments).set_live_orders_enabled, user.id, payload.enabled)
    except EnvironmentUnavailable as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
