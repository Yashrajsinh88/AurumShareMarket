from __future__ import annotations

from typing import Annotated, cast

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_current_user
from app.core.config import Settings, get_settings
from app.core.product import get_product_brand
from app.db.session import get_db_session
from app.models.user import User
from app.schemas.common import Timeframe
from app.schemas.instrument import InstrumentRead
from app.schemas.market_data import NormalizedCandle, NormalizedQuote, UnavailableCapability
from app.services.instruments import get_instrument, list_instruments
from app.services.market_stream import MarketStreamService

router = APIRouter(tags=["markets"])


def _service(request: Request) -> MarketStreamService:
    return cast(MarketStreamService, request.app.state.market_stream)


@router.get("/markets")
async def markets(
    request: Request,
    settings: Settings = Depends(get_settings),
    _user: User = Depends(get_current_user),
) -> dict[str, object]:
    brand = get_product_brand()
    return {
        "product": brand.model_dump(),
        "data_mode": settings.data_mode,
        "available_symbols": sorted(_service(request).symbols),
        "unavailable_symbols": sorted(settings.live_disabled_symbols)
        + (
            ["XAUUSD"]
            if settings.data_mode == "live" and settings.live_provider_name == "upstox"
            else []
        ),
        "markets": [
            {"id": "GOLD", "primary_instrument": "XAUUSD", "phase": 3},
            {"id": "INDIA", "primary_instruments": ["NIFTY", "BANKNIFTY"], "phase": 4},
        ],
    }


@router.get("/instruments", response_model=list[InstrumentRead])
async def instruments(
    request: Request,
    session: AsyncSession = Depends(get_db_session),
    _user: User = Depends(get_current_user),
) -> list[InstrumentRead]:
    records = await list_instruments(session)
    return [
        InstrumentRead.model_validate(record)
        for record in records
        if _service(request).provider.supports(record.symbol)
    ]


@router.get("/quotes/{symbol}", response_model=NormalizedQuote)
async def quote(
    symbol: str,
    request: Request,
    session: AsyncSession = Depends(get_db_session),
    _user: User = Depends(get_current_user),
) -> NormalizedQuote:
    if await get_instrument(session, symbol) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="instrument not found")
    try:
        return await _service(request).current_quote(symbol)
    except KeyError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="instrument not found"
        ) from exc
    except RuntimeError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Market data temporarily unavailable",
        ) from exc


@router.get("/candles/{symbol}", response_model=list[NormalizedCandle])
async def candles(
    symbol: str,
    request: Request,
    timeframe: Timeframe = Timeframe.M5,
    limit: Annotated[int, Query(ge=1, le=1000)] = 200,
    _user: User = Depends(get_current_user),
) -> list[NormalizedCandle]:
    try:
        return await _service(request).candles(symbol, timeframe, limit)
    except KeyError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="instrument not found"
        ) from exc
    except RuntimeError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Market data temporarily unavailable",
        ) from exc


@router.get(
    "/flow/{symbol}/{capability}", response_model=UnavailableCapability | list[dict[str, object]]
)
async def unavailable_flow_capability(
    symbol: str,
    capability: str,
    request: Request,
    _user: User = Depends(get_current_user),
) -> UnavailableCapability | list[dict[str, object]]:
    provider = _service(request).provider
    normalized = capability.lower()
    try:
        if normalized == "trades":
            return await provider.get_trades(symbol, 100)
        if normalized == "market_depth":
            return await provider.get_market_depth(symbol)
        if normalized == "open_interest":
            return await provider.get_open_interest(symbol)
    except KeyError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="instrument not found"
        ) from exc
    except RuntimeError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Market data temporarily unavailable",
        ) from exc
    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="capability not found")
