from __future__ import annotations

from typing import cast

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status

from app.api.dependencies import get_current_user
from app.engines.market_structure.schemas import (
    BreakoutEvent,
    LiquidityEvent,
    LiquidityLevel,
    MarketStructureSnapshot,
    MultiTimeframeState,
    RegimeState,
    StructureEvent,
)
from app.models.user import User
from app.schemas.common import Timeframe
from app.services.structure import StructureService

router = APIRouter(tags=["market structure"])


def _service(request: Request) -> StructureService:
    return cast(StructureService, request.app.state.structure_service)


def _not_found(symbol: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail=f"structure data unavailable for {symbol.strip().upper()}",
    )


@router.get("/structure/{symbol}", response_model=MarketStructureSnapshot)
async def structure(
    symbol: str,
    request: Request,
    timeframe: Timeframe = Timeframe.M15,
    _user: User = Depends(get_current_user),
) -> MarketStructureSnapshot:
    try:
        return _service(request).snapshot(symbol, timeframe)
    except KeyError as exc:
        raise _not_found(symbol) from exc


@router.get("/structure/{symbol}/multi-timeframe", response_model=MultiTimeframeState)
async def multi_timeframe(
    symbol: str,
    request: Request,
    _user: User = Depends(get_current_user),
) -> MultiTimeframeState:
    try:
        return _service(request).multi_timeframe(symbol)
    except KeyError as exc:
        raise _not_found(symbol) from exc


@router.get("/structure/{symbol}/events", response_model=list[StructureEvent])
async def structure_events(
    symbol: str,
    request: Request,
    timeframe: Timeframe | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    _user: User = Depends(get_current_user),
) -> list[StructureEvent]:
    return _service(request).structure_events(symbol, timeframe, limit)


@router.get("/liquidity/{symbol}", response_model=list[LiquidityLevel])
async def liquidity(
    symbol: str,
    request: Request,
    timeframe: Timeframe | None = None,
    _user: User = Depends(get_current_user),
) -> list[LiquidityLevel]:
    return _service(request).liquidity_levels(symbol, timeframe)


@router.get("/liquidity/{symbol}/events", response_model=list[LiquidityEvent])
async def liquidity_events(
    symbol: str,
    request: Request,
    timeframe: Timeframe | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    _user: User = Depends(get_current_user),
) -> list[LiquidityEvent]:
    return _service(request).liquidity_events(symbol, timeframe, limit)


@router.get("/breakouts/{symbol}", response_model=list[BreakoutEvent])
async def breakouts(
    symbol: str,
    request: Request,
    timeframe: Timeframe | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    _user: User = Depends(get_current_user),
) -> list[BreakoutEvent]:
    return _service(request).breakout_events(symbol, timeframe, limit)


@router.get("/regime/{symbol}", response_model=RegimeState)
async def regime(
    symbol: str,
    request: Request,
    timeframe: Timeframe = Timeframe.M15,
    _user: User = Depends(get_current_user),
) -> RegimeState:
    try:
        return _service(request).regime(symbol, timeframe)
    except KeyError as exc:
        raise _not_found(symbol) from exc
