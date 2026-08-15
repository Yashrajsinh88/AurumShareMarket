from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from app.engines.gold.events import evaluate_event_mode
from app.engines.gold.schemas import (
    Availability,
    EconomicEvent,
    EconomicEventCalendar,
    EconomicEventStatus,
    EventImportance,
    EventModeStatus,
    SessionName,
    SessionStatus,
)
from app.engines.gold.sessions import GoldSessionEngine, session_window
from app.schemas.common import DataMode, DataQuality, Freshness, Timeframe
from app.schemas.market_data import NormalizedCandle


def _candle(
    timestamp: datetime,
    open_: str,
    high: str,
    low: str,
    close: str,
    *,
    freshness: Freshness = Freshness.HISTORICAL,
    quality: DataQuality = DataQuality.VALID,
) -> NormalizedCandle:
    return NormalizedCandle(
        instrument="XAUUSD",
        timeframe=Timeframe.M5,
        timestamp=timestamp,
        open=Decimal(open_),
        high=Decimal(high),
        low=Decimal(low),
        close=Decimal(close),
        source="test",
        received_at=timestamp,
        latency_ms=0,
        freshness=freshness,
        quality=quality,
        data_mode=DataMode.DEMO,
    )


def test_session_windows_are_dst_aware() -> None:
    london_summer, _ = session_window(SessionName.LONDON, date(2026, 7, 15))
    london_winter, _ = session_window(SessionName.LONDON, date(2026, 1, 15))
    new_york_summer, _ = session_window(SessionName.NEW_YORK, date(2026, 7, 15))
    new_york_winter, _ = session_window(SessionName.NEW_YORK, date(2026, 1, 15))

    assert london_summer.hour == 7
    assert london_winter.hour == 8
    assert new_york_summer.hour == 12
    assert new_york_winter.hour == 13


def test_session_ohlc_excludes_future_stale_and_invalid_candles() -> None:
    as_of = datetime(2026, 7, 15, 10, tzinfo=UTC)
    candles = [
        _candle(datetime(2026, 7, 15, 7, tzinfo=UTC), "2400", "2402", "2399", "2401"),
        _candle(datetime(2026, 7, 15, 8, tzinfo=UTC), "2401", "2405", "2400", "2404"),
        _candle(
            datetime(2026, 7, 15, 8, 5, tzinfo=UTC),
            "2404",
            "2500",
            "2300",
            "2403",
            freshness=Freshness.STALE,
        ),
        _candle(
            datetime(2026, 7, 15, 8, 10, tzinfo=UTC),
            "2404",
            "2600",
            "2200",
            "2403",
            quality=DataQuality.INVALID,
        ),
        _candle(datetime(2026, 7, 15, 11, tzinfo=UTC), "2404", "2700", "2100", "2403"),
    ]

    snapshot = GoldSessionEngine().calculate(candles, [], [], as_of)
    london = next(item for item in snapshot.sessions if item.session is SessionName.LONDON)

    assert london.status is SessionStatus.OPEN
    assert london.candle_count == 2
    assert london.open == Decimal("2400")
    assert london.high == Decimal("2405")
    assert london.low == Decimal("2399")
    assert london.close == Decimal("2404")
    assert london.range == Decimal("6")


def test_event_mode_only_uses_stored_high_impact_future_events() -> None:
    as_of = datetime(2026, 7, 15, 12, tzinfo=UTC)
    event = EconomicEvent(
        id="event-1",
        name="US CPI",
        category="INFLATION",
        scheduled_at=as_of + timedelta(minutes=45),
        importance=EventImportance.HIGH,
        affected_assets=["XAUUSD"],
        status=EconomicEventStatus.UPCOMING,
        source="test-calendar",
        freshness=Freshness.LIVE,
        quality=DataQuality.VALID,
    )
    calendar = EconomicEventCalendar(
        as_of=as_of,
        availability=Availability.AVAILABLE,
        events=[event],
        source="test-calendar",
    )

    state = evaluate_event_mode(calendar, as_of, "RANGING", lead_minutes=60)

    assert state.status is EventModeStatus.ACTIVE
    assert state.minutes_until == 45
    assert state.next_event == event
    assert "no outcome is predicted" in state.reason


def test_event_mode_is_explicitly_unavailable_without_a_calendar() -> None:
    as_of = datetime(2026, 7, 15, 12, tzinfo=UTC)
    calendar = EconomicEventCalendar(
        as_of=as_of,
        availability=Availability.UNAVAILABLE,
        events=[],
        reason="No authorized calendar adapter is configured.",
    )

    state = evaluate_event_mode(calendar, as_of, None, lead_minutes=60)

    assert state.status is EventModeStatus.UNAVAILABLE
    assert state.breakout_reliability == "UNKNOWN"
    assert state.next_event is None
