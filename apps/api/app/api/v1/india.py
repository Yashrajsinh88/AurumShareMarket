from __future__ import annotations

from typing import cast

from fastapi import APIRouter, Depends, HTTPException, Request, status

from app.api.dependencies import get_current_user
from app.engines.india.schemas import (
    CorporateEventState,
    IndiaBreadthState,
    IndiaIndicesState,
    IndiaMarketState,
    RelativeStrengthSnapshot,
    SectorRotationState,
    StockUniverseState,
)
from app.models.user import User
from app.services.india import IndiaIntelligenceService

router = APIRouter(prefix="/india", tags=["india intelligence"])


def _service(request: Request) -> IndiaIntelligenceService:
    return cast(IndiaIntelligenceService, request.app.state.india_intelligence_service)


def _temporarily_unavailable() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail="India intelligence is temporarily unavailable; no state was substituted.",
    )


@router.get("/state", response_model=IndiaMarketState)
async def state(request: Request, _user: User = Depends(get_current_user)) -> IndiaMarketState:
    try:
        return _service(request).state()
    except KeyError as exc:
        raise _temporarily_unavailable() from exc


@router.get("/indices", response_model=IndiaIndicesState)
async def indices(request: Request, _user: User = Depends(get_current_user)) -> IndiaIndicesState:
    try:
        return _service(request).indices()
    except KeyError as exc:
        raise _temporarily_unavailable() from exc


@router.get("/universe", response_model=StockUniverseState)
async def universe(request: Request, _user: User = Depends(get_current_user)) -> StockUniverseState:
    try:
        return _service(request).universe()
    except KeyError as exc:
        raise _temporarily_unavailable() from exc


@router.get("/breadth", response_model=IndiaBreadthState)
async def breadth(request: Request, _user: User = Depends(get_current_user)) -> IndiaBreadthState:
    try:
        return _service(request).breadth()
    except KeyError as exc:
        raise _temporarily_unavailable() from exc


@router.get("/sectors", response_model=SectorRotationState)
async def sectors(request: Request, _user: User = Depends(get_current_user)) -> SectorRotationState:
    try:
        return _service(request).sectors()
    except KeyError as exc:
        raise _temporarily_unavailable() from exc


@router.get("/relative-strength/{symbol}", response_model=RelativeStrengthSnapshot)
async def relative_strength(
    symbol: str, request: Request, _user: User = Depends(get_current_user)
) -> RelativeStrengthSnapshot:
    try:
        return _service(request).relative_strength(symbol)
    except KeyError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="India equity relative-strength state not found",
        ) from exc


@router.get("/corporate-events", response_model=CorporateEventState)
async def corporate_events(
    request: Request, _user: User = Depends(get_current_user)
) -> CorporateEventState:
    try:
        return _service(request).corporate_events()
    except KeyError as exc:
        raise _temporarily_unavailable() from exc
