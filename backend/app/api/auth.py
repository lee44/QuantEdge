from typing import cast

from fastapi import APIRouter, Cookie, Depends, Header, HTTPException, Request, Response, status
from pydantic import BaseModel, EmailStr, Field

from app.core.config import get_settings
from app.services.auth import (
    CSRF_COOKIE,
    SESSION_COOKIE,
    AuthenticatedUser,
    AuthenticationError,
    AuthService,
)

router = APIRouter(prefix="/auth", tags=["auth"])


def auth_service(request: Request) -> AuthService:
    return cast(AuthService, request.app.state.auth)


class Credentials(BaseModel):
    email: EmailStr
    password: str = Field(min_length=12, max_length=256)


class UserRead(BaseModel):
    id: str
    email: str
    role: str


def current_user(
    request: Request,
    session_token: str | None = Cookie(default=None, alias=SESSION_COOKIE),
) -> AuthenticatedUser:
    user = auth_service(request).authenticate(session_token)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required"
        )
    return user


def csrf_protected(
    request: Request,
    session_token: str | None = Cookie(default=None, alias=SESSION_COOKIE),
    csrf_token: str | None = Header(default=None, alias="X-CSRF-Token"),
) -> None:
    if not auth_service(request).validate_csrf(session_token, csrf_token):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Invalid CSRF token")


@router.post("/bootstrap", response_model=UserRead, status_code=status.HTTP_201_CREATED)
async def bootstrap(payload: Credentials, request: Request) -> AuthenticatedUser:
    try:
        return auth_service(request).bootstrap_admin(str(payload.email), payload.password)
    except AuthenticationError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/login", response_model=UserRead)
async def login(payload: Credentials, request: Request, response: Response) -> AuthenticatedUser:
    try:
        issued = auth_service(request).login(str(payload.email), payload.password)
    except AuthenticationError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    settings = get_settings()
    max_age = settings.session_ttl_hours * 3600
    response.set_cookie(
        SESSION_COOKIE,
        issued.token,
        max_age=max_age,
        httponly=True,
        secure=settings.session_cookie_secure,
        samesite="strict",
        path="/",
    )
    response.set_cookie(
        CSRF_COOKIE,
        issued.csrf_token,
        max_age=max_age,
        httponly=False,
        secure=settings.session_cookie_secure,
        samesite="strict",
        path="/",
    )
    return issued.user


@router.get("/me", response_model=UserRead)
async def me(user: AuthenticatedUser = Depends(current_user)) -> AuthenticatedUser:
    return user


@router.post(
    "/logout", status_code=status.HTTP_204_NO_CONTENT, dependencies=[Depends(csrf_protected)]
)
async def logout(
    request: Request,
    response: Response,
    user: AuthenticatedUser = Depends(current_user),
    token: str | None = Cookie(default=None, alias=SESSION_COOKIE),
) -> None:
    auth_service(request).logout(token, user.id)
    response.delete_cookie(SESSION_COOKIE, path="/")
    response.delete_cookie(CSRF_COOKIE, path="/")
