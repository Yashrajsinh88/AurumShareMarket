from __future__ import annotations

from typing import cast

from fastapi import APIRouter, Depends, HTTPException, Request, status

from app.api.dependencies import get_current_user
from app.engines.gold.schemas import (
    EconomicEventCalendar,
    GoldAnalysis,
    GoldMacroState,
    GoldMarketState,
    GoldSessionsSnapshot,
)
from app.models.user import User
from app.services.gold import GoldIntelligenceService

router = APIRouter(prefix="/gold", tags=["gold intelligence"])


def _service(request: Request) -> GoldIntelligenceService:
    return cast(GoldIntelligenceService, request.app.state.gold_intelligence_service)


def _unavailable(exc: KeyError) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail="Gold intelligence is temporarily unavailable; no state was substituted.",
    )


@router.get("/state", response_model=GoldMarketState)
async def state(request: Request, _user: User = Depends(get_current_user)) -> GoldMarketState:
    try:
        return _service(request).state()
    except KeyError as exc:
        raise _unavailable(exc) from exc


@router.get("/sessions", response_model=GoldSessionsSnapshot)
async def sessions(
    request: Request, _user: User = Depends(get_current_user)
) -> GoldSessionsSnapshot:
    try:
        return _service(request).sessions()
    except KeyError as exc:
        raise _unavailable(exc) from exc


@router.get("/macro", response_model=GoldMacroState)
async def macro(request: Request, _user: User = Depends(get_current_user)) -> GoldMacroState:
    try:
        return _service(request).macro()
    except KeyError as exc:
        raise _unavailable(exc) from exc


@router.get("/events", response_model=EconomicEventCalendar)
async def events(
    request: Request, _user: User = Depends(get_current_user)
) -> EconomicEventCalendar:
    try:
        return _service(request).events()
    except KeyError as exc:
        raise _unavailable(exc) from exc


@router.get("/analysis", response_model=GoldAnalysis)
async def analysis(request: Request, _user: User = Depends(get_current_user)) -> GoldAnalysis:
    try:
        return _service(request).analysis()
    except KeyError as exc:
        raise _unavailable(exc) from exc
