from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from app.engines.gold.schemas import (
    GoldSessionsSnapshot,
    GoldSessionState,
    SessionName,
    SessionStatus,
)
from app.engines.gold.version import GOLD_INTELLIGENCE_ENGINE_VERSION
from app.engines.market_structure.schemas import BreakoutEvent, LiquidityEvent
from app.schemas.common import DataQuality, Freshness
from app.schemas.market_data import NormalizedCandle


@dataclass(frozen=True, slots=True)
class SessionDefinition:
    name: SessionName
    timezone: str
    opens_at: time
    closes_at: time


SESSION_DEFINITIONS: tuple[SessionDefinition, ...] = (
    SessionDefinition(SessionName.ASIA, "Asia/Tokyo", time(9), time(18)),
    SessionDefinition(SessionName.LONDON, "Europe/London", time(8), time(17)),
    SessionDefinition(SessionName.NEW_YORK, "America/New_York", time(8), time(17)),
)


def _aware_utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("session timestamps must be timezone-aware")
    return value.astimezone(UTC)


def _window(definition: SessionDefinition, venue_date: date) -> tuple[datetime, datetime]:
    zone = ZoneInfo(definition.timezone)
    starts_local = datetime.combine(venue_date, definition.opens_at, zone)
    closes_local = datetime.combine(venue_date, definition.closes_at, zone)
    if closes_local <= starts_local:
        closes_local += timedelta(days=1)
    return starts_local.astimezone(UTC), closes_local.astimezone(UTC)


def _status(as_of: datetime, starts_at: datetime, ends_at: datetime) -> SessionStatus:
    if as_of < starts_at:
        return SessionStatus.UPCOMING
    if as_of < ends_at:
        return SessionStatus.OPEN
    return SessionStatus.CLOSED


class GoldSessionEngine:
    def calculate(
        self,
        candles: list[NormalizedCandle],
        liquidity_events: list[LiquidityEvent],
        breakout_events: list[BreakoutEvent],
        as_of: datetime,
    ) -> GoldSessionsSnapshot:
        normalized_as_of = _aware_utc(as_of)
        sessions: list[GoldSessionState] = []
        for definition in SESSION_DEFINITIONS:
            zone = ZoneInfo(definition.timezone)
            venue_date = normalized_as_of.astimezone(zone).date()
            starts_at, ends_at = _window(definition, venue_date)
            session_candles = [
                candle
                for candle in candles
                if starts_at <= _aware_utc(candle.timestamp) < min(ends_at, normalized_as_of)
                and candle.quality is not DataQuality.INVALID
                and candle.freshness not in {Freshness.STALE, Freshness.UNAVAILABLE}
            ]
            related_liquidity = [
                event.id
                for event in liquidity_events
                if starts_at <= _aware_utc(event.confirmed_at) < min(ends_at, normalized_as_of)
            ]
            related_breakouts = [
                event.id
                for event in breakout_events
                if starts_at <= _aware_utc(event.confirmed_at) < min(ends_at, normalized_as_of)
            ]
            status = _status(normalized_as_of, starts_at, ends_at)
            if not session_candles:
                sessions.append(
                    GoldSessionState(
                        session=definition.name,
                        venue_timezone=definition.timezone,
                        venue_date=venue_date,
                        starts_at=starts_at,
                        ends_at=ends_at,
                        status=status,
                    )
                )
                continue
            sessions.append(
                GoldSessionState(
                    session=definition.name,
                    venue_timezone=definition.timezone,
                    venue_date=venue_date,
                    starts_at=starts_at,
                    ends_at=ends_at,
                    status=status,
                    open=session_candles[0].open,
                    high=max(item.high for item in session_candles),
                    low=min(item.low for item in session_candles),
                    close=session_candles[-1].close,
                    range=max(item.high for item in session_candles)
                    - min(item.low for item in session_candles),
                    candle_count=len(session_candles),
                    sweep_events=related_liquidity,
                    breakout_events=related_breakouts,
                    freshness=session_candles[-1].freshness,
                    quality=session_candles[-1].quality,
                )
            )
        available = [item for item in sessions if item.candle_count]
        return GoldSessionsSnapshot(
            as_of=normalized_as_of,
            engine_version=GOLD_INTELLIGENCE_ENGINE_VERSION,
            sessions=sessions,
            freshness=available[-1].freshness if available else Freshness.UNAVAILABLE,
            quality=available[-1].quality if available else DataQuality.UNAVAILABLE,
        )


def session_window(name: SessionName, venue_date: date) -> tuple[datetime, datetime]:
    definition = next(item for item in SESSION_DEFINITIONS if item.name is name)
    return _window(definition, venue_date)
