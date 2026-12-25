from __future__ import annotations

from typing import cast

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_current_user
from app.core.config import Settings, get_settings
from app.db.session import get_db_session
from app.engines.setups.schemas import (
    SetupCandidate,
    SetupDirection,
    SetupHistory,
    SetupMarket,
    SetupScanFeed,
    SetupScanSummary,
    SetupStatus,
)
from app.models.user import User
from app.schemas.common import DataMode
from app.services.opportunity_board import OpportunityBoard, build_opportunity_board
from app.services.setups import SetupScannerService

router = APIRouter(prefix="/setups", tags=["setup scanner"])


@router.get("/opportunities", response_model=OpportunityBoard)
async def opportunities(
    session: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_settings),
    _user: User = Depends(get_current_user),
) -> OpportunityBoard:
    return await build_opportunity_board(session, DataMode(settings.data_mode))


def _service(request: Request) -> SetupScannerService:
    return cast(SetupScannerService, request.app.state.setup_scanner_service)


def _csv_statuses(value: str | None) -> set[SetupStatus]:
    if not value:
        return set()
    try:
        return {SetupStatus(item.strip().upper()) for item in value.split(",") if item.strip()}
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="One or more setup statuses are invalid.",
        ) from exc


def _csv_directions(value: str | None) -> set[SetupDirection]:
    if not value:
        return set()
    try:
        return {SetupDirection(item.strip().upper()) for item in value.split(",") if item.strip()}
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="One or more setup directions are invalid.",
        ) from exc


@router.get("", response_model=SetupScanFeed)
async def feed(
    request: Request,
    market: SetupMarket | None = None,
    statuses: str | None = Query(default=None, max_length=256),
    directions: str | None = Query(default=None, max_length=128),
    minimum_quality: int = Query(default=0, ge=0, le=100),
    limit: int = Query(default=100, ge=1, le=200),
    _user: User = Depends(get_current_user),
) -> SetupScanFeed:
    return _service(request).feed(
        market=market,
        statuses=_csv_statuses(statuses),
        directions=_csv_directions(directions),
        minimum_quality=minimum_quality,
        limit=limit,
    )


@router.get("/summary", response_model=SetupScanSummary)
async def summary(request: Request, _user: User = Depends(get_current_user)) -> SetupScanSummary:
    return _service(request).summary()


@router.get("/{symbol}/history", response_model=SetupHistory)
async def history(
    symbol: str,
    request: Request,
    limit: int = Query(default=100, ge=1, le=500),
    _user: User = Depends(get_current_user),
) -> SetupHistory:
    try:
        return await _service(request).history(symbol, limit)
    except KeyError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Setup history was not found for this instrument.",
        ) from exc


@router.get("/{symbol}", response_model=SetupCandidate)
async def candidate(
    symbol: str, request: Request, _user: User = Depends(get_current_user)
) -> SetupCandidate:
    try:
        return _service(request).candidate(symbol)
    except KeyError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Setup candidate was not found for this instrument.",
        ) from exc
