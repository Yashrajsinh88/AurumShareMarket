from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_current_user, require_csrf
from app.core.config import Settings, get_settings
from app.db.session import get_db_session
from app.models.user import User
from app.schemas.auth import AuthResponse, Credentials, MessageResponse, UserRead
from app.services.audit import AuditOutcome, add_audit_log, identity_fingerprint
from app.services.auth import (
    AuthenticationError,
    AuthService,
    EmailAlreadyRegisteredError,
    IssuedSession,
)
from app.services.rate_limit import RateLimiter

router = APIRouter(prefix="/auth", tags=["authentication"])


def _client_ip(request: Request) -> str | None:
    return request.client.host[:64] if request.client else None


async def _enforce_rate_limit(request: Request, settings: Settings, action: str) -> None:
    limiter: RateLimiter = request.app.state.rate_limiter
    key = f"auth:{action}:{_client_ip(request) or 'unknown'}"
    if not await limiter.allow(key, settings.auth_rate_limit, settings.auth_rate_window_seconds):
        request.app.state.metrics.record_rate_limit_rejection("auth")
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="too many authentication attempts; retry later",
        )


def _set_auth_cookies(response: Response, issued: IssuedSession, settings: Settings) -> None:
    access_max_age = max(
        0,
        int(
            (
                issued.access_expires_at - datetime.now(issued.access_expires_at.tzinfo)
            ).total_seconds()
        ),
    )
    refresh_max_age = max(
        0,
        int(
            (
                issued.refresh_expires_at - datetime.now(issued.refresh_expires_at.tzinfo)
            ).total_seconds()
        ),
    )
    response.set_cookie(
        "aurum_access",
        issued.access_token,
        httponly=True,
        path="/",
        max_age=access_max_age,
        secure=settings.cookie_secure,
        samesite=settings.cookie_samesite,
        domain=settings.cookie_domain,
    )
    response.set_cookie(
        "aurum_refresh",
        issued.refresh_token,
        httponly=True,
        path="/api/v1/auth",
        max_age=refresh_max_age,
        secure=settings.cookie_secure,
        samesite=settings.cookie_samesite,
        domain=settings.cookie_domain,
    )
    response.set_cookie(
        "aurum_csrf",
        issued.csrf_token,
        httponly=False,
        path="/",
        max_age=refresh_max_age,
        secure=settings.cookie_secure,
        samesite=settings.cookie_samesite,
        domain=settings.cookie_domain,
    )


def _clear_auth_cookies(response: Response, settings: Settings) -> None:
    for name, path in (
        ("aurum_access", "/"),
        ("aurum_refresh", "/api/v1/auth"),
        ("aurum_csrf", "/"),
    ):
        response.delete_cookie(
            name,
            path=path,
            domain=settings.cookie_domain,
            secure=settings.cookie_secure,
            samesite=settings.cookie_samesite,
        )


def _response(issued: IssuedSession) -> AuthResponse:
    return AuthResponse(
        user=UserRead.model_validate(issued.user),
        access_expires_at=issued.access_expires_at,
        csrf_token=issued.csrf_token,
    )


@router.post("/register", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
async def register(
    credentials: Credentials,
    request: Request,
    response: Response,
    session: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_settings),
) -> AuthResponse:
    if not settings.registration_enabled:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="registration is disabled"
        )
    await _enforce_rate_limit(request, settings, "register")
    try:
        issued = await AuthService(settings).register(
            session,
            credentials,
            _client_ip(request),
            request.headers.get("user-agent"),
            getattr(request.state, "request_id", None),
        )
    except EmailAlreadyRegisteredError as exc:
        add_audit_log(
            session,
            action="auth.register",
            resource_type="identity",
            resource_id=identity_fingerprint(str(credentials.email)),
            ip_address=_client_ip(request),
            request_id=getattr(request.state, "request_id", None),
            outcome=AuditOutcome.DENIED,
            payload={"reason": "identity_already_registered"},
        )
        await session.commit()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    _set_auth_cookies(response, issued, settings)
    return _response(issued)


@router.post("/login", response_model=AuthResponse)
async def login(
    credentials: Credentials,
    request: Request,
    response: Response,
    session: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_settings),
) -> AuthResponse:
    await _enforce_rate_limit(request, settings, "login")
    try:
        issued = await AuthService(settings).login(
            session,
            credentials,
            _client_ip(request),
            request.headers.get("user-agent"),
            getattr(request.state, "request_id", None),
        )
    except AuthenticationError as exc:
        add_audit_log(
            session,
            action="auth.login",
            resource_type="identity",
            resource_id=identity_fingerprint(str(credentials.email)),
            ip_address=_client_ip(request),
            request_id=getattr(request.state, "request_id", None),
            outcome=AuditOutcome.DENIED,
            payload={"reason": "invalid_credentials_or_account"},
        )
        await session.commit()
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(exc)) from exc
    _set_auth_cookies(response, issued, settings)
    return _response(issued)


@router.post("/refresh", response_model=AuthResponse, dependencies=[Depends(require_csrf)])
async def refresh(
    request: Request,
    response: Response,
    session: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_settings),
) -> AuthResponse:
    refresh_token = request.cookies.get("aurum_refresh")
    if not refresh_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="refresh session missing"
        )
    try:
        issued = await AuthService(settings).rotate(
            session,
            refresh_token,
            _client_ip(request),
            request.headers.get("user-agent"),
            getattr(request.state, "request_id", None),
        )
    except AuthenticationError as exc:
        _clear_auth_cookies(response, settings)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(exc)) from exc
    _set_auth_cookies(response, issued, settings)
    return _response(issued)


@router.post("/logout", response_model=MessageResponse, dependencies=[Depends(require_csrf)])
async def logout(
    request: Request,
    response: Response,
    session: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_settings),
) -> MessageResponse:
    await AuthService(settings).revoke(
        session,
        request.cookies.get("aurum_refresh"),
        ip_address=_client_ip(request),
        request_id=getattr(request.state, "request_id", None),
    )
    _clear_auth_cookies(response, settings)
    return MessageResponse(message="signed out")


@router.get("/me", response_model=UserRead)
async def me(user: User = Depends(get_current_user)) -> UserRead:
    return UserRead.model_validate(user)
