from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_current_user
from app.core.config import Settings, get_settings
from app.db.session import get_db_session
from app.models.options import OptionChainCapture, OrbPaperLog, SweepPaperLog
from app.models.user import User
from app.services.orb_journal import PaperLogEntry, load_paper_result
from app.services.orb_paper import IST, PaperResult, utc
from app.services.sweep_signal import SweepSnapshot, load_sweep_snapshot

router = APIRouter(prefix="/options", tags=["options research"])


@router.get("/sweep-signal", response_model=SweepSnapshot)
async def sweep_signal(
    session: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_settings),
    _user: User = Depends(get_current_user),
    day: date | None = None,
) -> SweepSnapshot:
    if settings.data_mode != "live":
        raise HTTPException(status_code=503, detail="Sweep research requires captured Upstox data")
    now = datetime.now(UTC)
    today = now.astimezone(IST).date()
    if day is not None and day > today:
        raise HTTPException(status_code=422, detail="Choose today or a past session")
    return await load_sweep_snapshot(session, day or today, now)


@router.get("/orb-paper", response_model=PaperResult)
async def orb_paper(
    session: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_settings),
    _user: User = Depends(get_current_user),
    day: date | None = None,
    units: Annotated[int, Query(ge=1, le=10000)] = 1,
    round_trip_cost: Annotated[Decimal | None, Query(ge=0, le=100000, decimal_places=2)] = None,
) -> PaperResult:
    if settings.data_mode != "live":
        raise HTTPException(status_code=503, detail="ORB replay requires captured Upstox data")
    now = datetime.now(UTC)
    today = now.astimezone(IST).date()
    if day and day > today:
        raise HTTPException(status_code=422, detail="Choose today or a past session")
    if day is None and today.weekday() >= 5:
        latest = await session.scalar(
            select(OptionChainCapture.observed_at)
            .where(OptionChainCapture.symbol == "NIFTY", OptionChainCapture.source == "upstox")
            .order_by(OptionChainCapture.observed_at.desc())
            .limit(1)
        )
        day = utc(latest).astimezone(IST).date() if latest else today
    return await load_paper_result(
        session,
        day or today,
        now,
        units=units,
        round_trip_cost=round_trip_cost,
        quote_window=timedelta(seconds=settings.option_capture_interval_seconds * 2),
    )


@router.get("/orb-paper/history", response_model=list[PaperLogEntry])
async def orb_paper_history(
    session: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_settings),
    _user: User = Depends(get_current_user),
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
) -> list[PaperLogEntry]:
    if settings.data_mode != "live":
        raise HTTPException(status_code=503, detail="ORB history requires live mode")
    rows = await session.scalars(
        select(OrbPaperLog)
        .order_by(OrbPaperLog.recorded_at.desc(), OrbPaperLog.id.desc())
        .limit(limit)
    )
    return [
        PaperLogEntry(
            recorded_at=utc(row.recorded_at), result=PaperResult.model_validate(row.result)
        )
        for row in rows
    ]


@router.get("/orb-paper/review", response_model=list[PaperLogEntry])
async def orb_paper_review(
    session: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_settings),
    _user: User = Depends(get_current_user),
    limit: Annotated[int, Query(ge=1, le=100)] = 60,
) -> list[PaperLogEntry]:
    if settings.data_mode != "live":
        raise HTTPException(status_code=503, detail="ORB review requires live mode")
    ranked = select(
        OrbPaperLog.id.label("id"),
        func.row_number()
        .over(
            partition_by=OrbPaperLog.session,
            order_by=(OrbPaperLog.recorded_at.desc(), OrbPaperLog.id.desc()),
        )
        .label("rank"),
    ).subquery()
    rows = await session.scalars(
        select(OrbPaperLog)
        .where(OrbPaperLog.id.in_(select(ranked.c.id).where(ranked.c.rank == 1)))
        .order_by(OrbPaperLog.session.desc())
        .limit(limit)
    )
    return [
        PaperLogEntry(
            recorded_at=utc(row.recorded_at), result=PaperResult.model_validate(row.result)
        )
        for row in rows
    ]


@router.get("/capture-status")
async def capture_status(
    session: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_settings),
    _user: User = Depends(get_current_user),
) -> dict[str, object]:
    if not settings.option_capture_enabled:
        return {"status": "DISABLED", "source": "upstox", "quote_time_status": "UNVERIFIED"}
    latest = await session.scalar(
        select(OptionChainCapture)
        .where(OptionChainCapture.symbol == "NIFTY")
        .order_by(OptionChainCapture.observed_at.desc())
        .limit(1)
    )
    if latest is None:
        return {"status": "NO_SNAPSHOTS", "source": "upstox", "quote_time_status": "UNVERIFIED"}
    observed_at = latest.observed_at
    if observed_at.tzinfo is None:
        observed_at = observed_at.replace(tzinfo=UTC)
    age = (datetime.now(UTC) - observed_at).total_seconds()
    return {
        "status": "RECENT" if age <= settings.option_capture_interval_seconds * 2 else "STALE",
        "source": latest.source,
        "symbol": latest.symbol,
        "expiry": latest.expiry.isoformat(),
        "observed_at": observed_at.isoformat(),
        "quote_time_status": latest.quote_time_status,
        "contracts_saved": latest.contracts_saved,
        "contracts_skipped": latest.contracts_skipped,
    }


@router.get("/sweep-paper/history")
async def sweep_paper_history(
    session: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_settings),
    _user: User = Depends(get_current_user),
    day: date | None = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
) -> list[dict[str, object]]:
    if settings.data_mode != "live":
        raise HTTPException(status_code=503, detail="Sweep journal requires live mode")
    query = (
        select(SweepPaperLog)
        .order_by(SweepPaperLog.recorded_at.desc(), SweepPaperLog.sequence.desc())
        .limit(limit)
    )
    if day is not None:
        query = query.where(SweepPaperLog.session == day)
    rows = await session.scalars(query)
    return [
        {"sequence": row.sequence, "recorded_at": utc(row.recorded_at), "result": row.result}
        for row in rows
    ]
