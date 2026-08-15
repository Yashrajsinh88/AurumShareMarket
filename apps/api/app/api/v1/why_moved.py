from __future__ import annotations

from datetime import datetime
from typing import cast

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status

from app.api.dependencies import get_current_user
from app.engines.why_moved.schemas import (
    AttributionWindow,
    WhyMovedAttribution,
    WhyMovedInstrumentCatalog,
)
from app.models.user import User
from app.services.why_moved import WhyMovedService

router = APIRouter(prefix="/why-moved", tags=["why market moved"])


def _service(request: Request) -> WhyMovedService:
    return cast(WhyMovedService, request.app.state.why_moved_service)


@router.get("", response_model=WhyMovedInstrumentCatalog)
async def instruments(
    request: Request, _user: User = Depends(get_current_user)
) -> WhyMovedInstrumentCatalog:
    return _service(request).catalog()


@router.get("/{symbol}", response_model=WhyMovedAttribution)
async def attribution(
    symbol: str,
    request: Request,
    window: AttributionWindow = AttributionWindow.H1,
    as_of: datetime | None = Query(default=None),
    _user: User = Depends(get_current_user),
) -> WhyMovedAttribution:
    try:
        return await _service(request).analyze(symbol, window, as_of=as_of)
    except KeyError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Why-market-moved attribution is not supported for this instrument.",
        ) from exc
    except LookupError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
