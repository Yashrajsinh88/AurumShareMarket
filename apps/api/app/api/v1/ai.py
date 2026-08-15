from __future__ import annotations

from typing import cast

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status

from app.ai.schemas import (
    AIAnalyzeRequest,
    AICapabilities,
    AIChatRequest,
    AIChatResponse,
    AIHistory,
)
from app.api.dependencies import get_current_user, require_csrf
from app.core.config import Settings, get_settings
from app.models.user import User
from app.services.ai import AICommandCenterService
from app.services.rate_limit import RateLimiter

router = APIRouter(prefix="/ai", tags=["AI command center"])


def _service(request: Request) -> AICommandCenterService:
    return cast(AICommandCenterService, request.app.state.ai_command_center_service)


async def _enforce_rate_limit(request: Request, settings: Settings, user: User) -> None:
    limiter: RateLimiter = request.app.state.rate_limiter
    if not await limiter.allow(
        f"ai:chat:{user.id}",
        settings.ai_chat_rate_limit,
        settings.ai_chat_rate_window_seconds,
    ):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="AI command-center rate limit reached; retry later.",
        )


@router.get("/capabilities", response_model=AICapabilities)
async def capabilities(
    request: Request,
    _user: User = Depends(get_current_user),
) -> AICapabilities:
    return _service(request).capabilities()


@router.get("/history", response_model=AIHistory)
async def history(
    request: Request,
    limit: int = Query(default=20, ge=1, le=100),
    user: User = Depends(get_current_user),
) -> AIHistory:
    return await _service(request).history(user, limit)


@router.post(
    "/chat",
    response_model=AIChatResponse,
    dependencies=[Depends(require_csrf)],
)
async def chat(
    payload: AIChatRequest,
    request: Request,
    user: User = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> AIChatResponse:
    await _enforce_rate_limit(request, settings, user)
    try:
        return await _service(request).chat(payload, user)
    except KeyError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="The requested instrument is not supported by the AI command center.",
        ) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc


@router.post(
    "/analyze",
    response_model=AIChatResponse,
    dependencies=[Depends(require_csrf)],
)
async def analyze(
    payload: AIAnalyzeRequest,
    request: Request,
    user: User = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> AIChatResponse:
    await _enforce_rate_limit(request, settings, user)
    try:
        return await _service(request).analyze(payload, user)
    except KeyError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="The requested instrument is not supported by the AI command center.",
        ) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc
