"""Authenticated settings routes for user-owned integration secrets."""

from asyncio import to_thread
from pathlib import Path
from errno import errorcode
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
    archive_path = request.app.state.settings.huggingface_market_data_path
    return {**service.status(user.id),
            "market_data_archive_available": bool(archive_path and Path(archive_path).is_file()),
            "local_llm_host_value": service.get(user.id, "local_llm_host"),
            "local_llm_model_value": service.get(user.id, "local_llm_model"),
            "ollama_model_value": service.get(user.id, "ollama_model"),
            "lm_studio_model_value": service.get(user.id, "lm_studio_model"),
            "research_provider_value": service.get(user.id, "research_provider")}


@router.post("/market-data/download")
async def download_market_data_archive(request: Request, response: Response, user: AuthenticatedUser = Depends(current_user), _csrf: None = Depends(csrf_protected)) -> dict[str, bool]:
    """Download the public historical parquet archive to the configured backend path.

    Args:
        request: Request carrying backend settings.
        response: Response used to prevent caching.
        user: Authenticated user initiating the download.
        _csrf: CSRF validation dependency.

    Returns:
        Whether the archive is available at the configured path.

    Raises:
        HTTPException: If the destination is not configured or the download fails.
    """
    del user
    response.headers["Cache-Control"] = "no-store"
    configured_path = request.app.state.settings.huggingface_market_data_path
    if not configured_path:
        raise HTTPException(status_code=503, detail="Configure HUGGINGFACE_MARKET_DATA_PATH before downloading the archive")
    destination = Path(configured_path)
    operation = "prepare destination directory"
    try:
        from huggingface_hub import hf_hub_download

        await to_thread(destination.parent.mkdir, parents=True, exist_ok=True)

        operation = "download or write archive"
        await to_thread(
            hf_hub_download,
            repo_id="CryptoSpartan/stocks_bars_1m",
            filename=destination.name,
            repo_type="dataset",
            local_dir=str(destination.parent),
        )
    except Exception as exc:
        # Keep the specific Hub or filesystem failure visible to the operator;
        # the exception string contains no user credential material.
        reason = str(exc).strip() or type(exc).__name__
        filesystem_error = exc
        while filesystem_error.__cause__ is not None:
            filesystem_error = filesystem_error.__cause__
        if isinstance(filesystem_error, OSError):
            error_name = errorcode.get(filesystem_error.errno or 0, "OS_ERROR")
            error_path = filesystem_error.filename or str(destination)
            reason = (
                f"{operation} failed at '{error_path}': {error_name} "
                f"(errno {filesystem_error.errno}): {filesystem_error.strerror or reason}"
            )
            if isinstance(filesystem_error, PermissionError):
                reason += ". Check write and execute access for the backend user on this path and its parent directories."
        else:
            reason = f"{operation} failed: {type(exc).__name__}: {reason}"
        raise HTTPException(status_code=502, detail=f"Market data download failed: {reason}") from exc
    if not destination.is_file():
        raise HTTPException(status_code=502, detail="Dataset download completed without the configured parquet file")
    return {"downloaded": True}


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
