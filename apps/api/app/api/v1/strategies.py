from __future__ import annotations

import asyncio
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Annotated

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from app.api.dependencies import get_current_user
from app.core.config import Settings, get_settings
from app.models.user import User
from app.providers.live import LiveProviderError
from app.providers.upstox import UpstoxMarketDataProvider
from app.schemas.common import Timeframe
from app.schemas.market_data import NormalizedCandle
from app.services.nse_calendar import NSE_FO_CLOSED_2026
from app.services.orb_paper import IST
from app.services.strategy_research import SpotBacktest, SpotStrategy, run_spot_backtest

router = APIRouter(prefix="/strategies", tags=["strategy research"])


class StrategyRead(BaseModel):
    id: str
    name: str
    status: str
    description: str
    data: str
    backtest: bool
    paper: bool
    timeframes: list[Timeframe]


@router.get("", response_model=list[StrategyRead])
async def catalog(_user: User = Depends(get_current_user)) -> list[StrategyRead]:
    return [
        StrategyRead(
            id="nifty-orb",
            name="NIFTY 30-minute ORB",
            status="Paper research",
            description="A confirmed close outside the opening range, with an ATR risk filter.",
            data=(
                "Intraday: first 30-minute range from selected bars. 1D: separate "
                "prior-session range breakout. Option paper recorder remains 5m."
            ),
            backtest=True,
            paper=True,
            timeframes=[Timeframe.M5, Timeframe.M15, Timeframe.M30, Timeframe.D1],
        ),
        StrategyRead(
            id="nifty-sweep",
            name="Previous-day sweep / reclaim",
            status="Research only",
            description=(
                "Price crosses a previous-session extreme and closes back inside. "
                "The earlier NIFTY holdout was negative."
            ),
            data=(
                "Upstox NIFTY spot candles and the previous complete session. "
                "5m and 1D use ATR14; 15m/30m use ATR5."
            ),
            backtest=True,
            paper=False,
            timeframes=[Timeframe.M5, Timeframe.M15, Timeframe.M30, Timeframe.D1],
        ),
        StrategyRead(
            id="nifty-swing-breakout",
            name="NIFTY daily trend breakout",
            status="Unverified research",
            description=(
                "Daily close above the prior 20-session high with SMA20 above SMA50; "
                "next-session open entry, 2 ATR stop, 3 ATR target, maximum 10 sessions."
            ),
            data=(
                "Daily signal from Upstox spot candles. Selected timeframe controls "
                "execution resolution; no option P&L."
            ),
            backtest=True,
            paper=False,
            timeframes=[Timeframe.M5, Timeframe.M15, Timeframe.M30, Timeframe.D1],
        ),
        StrategyRead(
            id="video-ce",
            name="3-minute CE momentum",
            status="Unverified candidate",
            description="Futures momentum with Supertrend, RSI, R1, Bollinger and Williams %R.",
            data="Needs aligned 3-minute NIFTY futures and historical option quotes.",
            backtest=False,
            paper=False,
            timeframes=[],
        ),
        StrategyRead(
            id="video-pe",
            name="3-minute PE momentum",
            status="Unverified candidate",
            description="Spot breakdown with Supertrend, RSI, S1, Bollinger Bands and ADX.",
            data="Needs aligned 3-minute NIFTY spot candles and historical option quotes.",
            backtest=False,
            paper=False,
            timeframes=[],
        ),
    ]


@router.get("/{strategy}/spot-backtest", response_model=SpotBacktest)
async def spot_backtest(
    strategy: SpotStrategy,
    start: date,
    end: date,
    settings: Settings = Depends(get_settings),
    _user: User = Depends(get_current_user),
    cost_points: Annotated[Decimal, Query(ge=0, le=100, decimal_places=2)] = Decimal(2),
    timeframe: Timeframe = Timeframe.M5,
) -> SpotBacktest:
    today = datetime.now(IST).date()
    if not date(2022, 1, 1) <= start <= end < today or (end - start).days >= 180:
        raise HTTPException(
            status_code=422,
            detail="Choose up to 180 calendar days from January 2022 through yesterday (IST).",
        )
    allowed = {
        name: {Timeframe.M5, Timeframe.M15, Timeframe.M30, Timeframe.D1}
        for name in ("nifty-orb", "nifty-sweep", "nifty-swing-breakout")
    }
    if timeframe not in allowed[strategy]:
        raise HTTPException(
            status_code=422, detail="This strategy does not support that timeframe."
        )
    token = settings.upstox_access_token
    if (
        settings.data_mode != "live"
        or token is None
        or settings.live_provider_name not in {"upstox", "twelve_upstox"}
    ):
        raise HTTPException(
            status_code=503, detail="Connect an authorized Upstox live source to run this backtest."
        )
    lookback = (
        140
        if strategy == "nifty-swing-breakout"
        else 40
        if timeframe is Timeframe.D1
        else 10
        if strategy == "nifty-sweep"
        else 0
    )
    earliest = date(2021, 1, 1) if timeframe is Timeframe.D1 else date(2022, 1, 1)
    requests: list[tuple[Timeframe, date, date]] = []

    def add_windows(frame: Timeframe, first: date) -> None:
        cursor = max(date(2021, 1, 1) if frame is Timeframe.D1 else earliest, first)
        window_days = (
            27 if frame in {Timeframe.M5, Timeframe.M15} else 83 if frame is Timeframe.M30 else 365
        )
        while cursor <= end:
            last = min(end, cursor + timedelta(days=window_days))
            requests.append((frame, cursor, last))
            cursor = last + timedelta(days=1)

    selected_lookback = (
        lookback if timeframe is Timeframe.D1 else (10 if strategy == "nifty-sweep" else 0)
    )
    add_windows(timeframe, start - timedelta(days=selected_lookback))
    if strategy == "nifty-swing-breakout" and timeframe is not Timeframe.D1:
        add_windows(Timeframe.D1, start - timedelta(days=140))
    try:
        async with httpx.AsyncClient(
            base_url="https://api.upstox.com", timeout=settings.upstox_timeout_seconds
        ) as client:
            provider = UpstoxMarketDataProvider(
                access_token=token.get_secret_value(),
                symbol_map=settings.upstox_symbol_map,
                timeout_seconds=settings.upstox_timeout_seconds,
                quote_stale_after_seconds=settings.quote_stale_after_seconds,
                client=client,
            )
            gate = asyncio.Semaphore(3)

            async def fetch(frame: Timeframe, first: date, last: date) -> list[NormalizedCandle]:
                async with gate:
                    return await provider.get_historical_candles("NIFTY", frame, first, last)

            results = await asyncio.gather(
                *(fetch(frame, first, last) for frame, first, last in requests),
                return_exceptions=True,
            )
    except (LiveProviderError, KeyError, ValueError) as exc:
        raise HTTPException(
            status_code=503,
            detail="Upstox historical data unavailable. Check the source connection and token.",
        ) from exc
    if any(isinstance(result, Exception) for result in results):
        raise HTTPException(
            status_code=503,
            detail="Upstox historical data unavailable. Check the source connection and token.",
        )
    candles = [
        bar
        for (frame, _, _), result in zip(requests, results, strict=True)
        if frame is timeframe and isinstance(result, list)
        for bar in result
    ]
    daily_candles = [
        bar
        for (frame, _, _), result in zip(requests, results, strict=True)
        if frame is Timeframe.D1 and frame is not timeframe and isinstance(result, list)
        for bar in result
    ]
    try:
        return run_spot_backtest(
            strategy,
            start,
            end,
            cost_points,
            candles,
            timeframe,
            daily_candles,
            known_closed_days=NSE_FO_CLOSED_2026,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=503, detail="Historical candle coverage is invalid for research."
        ) from exc
