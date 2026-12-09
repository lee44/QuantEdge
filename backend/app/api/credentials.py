"""Authenticated settings routes for user-owned integration secrets."""

from typing import Literal, cast

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, SecretStr

from app.api.auth import csrf_protected, current_user
from app.services.auth import AuthenticatedUser
from app.services.credentials import CredentialService, CredentialUnavailable

router = APIRouter(prefix="/credentials", tags=["credentials"])
CredentialName = Literal[
    "alpaca_api_key", "alpaca_secret_key", "openai_api_key", "tauric_api_key",
    "alpaca_paper_api_key", "alpaca_paper_secret_key",
    "alpaca_live_api_key", "alpaca_live_secret_key",
    "alpaca_market_data_source", "local_llm_host", "local_llm_model",
    "ollama_model", "lm_studio_model",
    "research_provider",
]


class CredentialWrite(BaseModel):
    value: SecretStr


@router.get("")
async def credential_status(request: Request, response: Response, user: AuthenticatedUser = Depends(current_user)) -> dict[str, bool | str | None]:
    """Report credential presence and non-secret research settings.

    Args:
        request: Request carrying the credential service.
        response: Response used to prevent caching.
        user: Authenticated user.

    Returns:
        Credential presence flags and research provider and model identifiers.
    """
    response.headers["Cache-Control"] = "no-store"
    service = cast(CredentialService, request.app.state.credentials)
    return {**service.status(user.id),
            "local_llm_model_value": service.get(user.id, "local_llm_model"),
            "ollama_model_value": service.get(user.id, "ollama_model"),
            "lm_studio_model_value": service.get(user.id, "lm_studio_model"),
            "research_provider_value": service.get(user.id, "research_provider")}


@router.put("/{name}")
async def save_credential(name: CredentialName, payload: CredentialWrite, request: Request, response: Response, user: AuthenticatedUser = Depends(current_user), _csrf: None = Depends(csrf_protected)) -> dict[str, bool]:
    """Encrypt and save one credential for the current user.

    Args:
        name: Allowlisted credential name.
        payload: New secret value.
        request: Request carrying the credential service.
        response: Response used to prevent caching.
        user: Authenticated user.
        _csrf: CSRF validation dependency.

    Returns:
        Confirmation without secret data.
    """
    response.headers["Cache-Control"] = "no-store"
    try:
        request.app.state.credentials.put(user.id, name, payload.value.get_secret_value())
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except CredentialUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return {"configured": True}


@router.delete("/{name}", status_code=204)
async def remove_credential(name: CredentialName, request: Request, response: Response, user: AuthenticatedUser = Depends(current_user), _csrf: None = Depends(csrf_protected)) -> None:
    """Remove one credential belonging to the current user.

    Args:
        name: Allowlisted credential name.
        request: Request carrying the credential service.
        response: Response used to prevent caching.
        user: Authenticated user.
        _csrf: CSRF validation dependency.
    """
    response.headers["Cache-Control"] = "no-store"
    request.app.state.credentials.delete(user.id, name)
