from __future__ import annotations

from datetime import UTC, datetime

from app.engines.gold.schemas import (
    Availability,
    EconomicEventCalendar,
    EconomicEventStatus,
    EventImportance,
    EventModeState,
    EventModeStatus,
)


def evaluate_event_mode(
    calendar: EconomicEventCalendar,
    as_of: datetime,
    market_condition: str | None,
    lead_minutes: int,
) -> EventModeState:
    normalized = as_of.astimezone(UTC)
    if calendar.availability is Availability.UNAVAILABLE:
        return EventModeState(
            status=EventModeStatus.UNAVAILABLE,
            as_of=normalized,
            market_condition=market_condition,
            breakout_reliability="UNKNOWN",
            reason=calendar.reason or "Economic event source is unavailable.",
        )
    candidates = sorted(
        (
            event
            for event in calendar.events
            if event.importance is EventImportance.HIGH
            and event.status in {EconomicEventStatus.UPCOMING, EconomicEventStatus.LIVE}
            and event.scheduled_at >= normalized
        ),
        key=lambda item: item.scheduled_at,
    )
    if not candidates:
        return EventModeState(
            status=EventModeStatus.INACTIVE,
            as_of=normalized,
            market_condition=market_condition,
            breakout_reliability="NORMAL",
            reason="No stored high-impact Gold event is inside the monitored horizon.",
        )
    next_event = candidates[0]
    minutes_until = max(0, int((next_event.scheduled_at - normalized).total_seconds() // 60))
    active = minutes_until <= lead_minutes
    return EventModeState(
        status=EventModeStatus.ACTIVE if active else EventModeStatus.INACTIVE,
        as_of=normalized,
        next_event=next_event,
        minutes_until=minutes_until,
        market_condition=market_condition,
        breakout_reliability="REDUCED_UNTIL_EVENT" if active else "NORMAL",
        reason=(
            f"High-impact event is within {lead_minutes} minutes; no outcome is predicted."
            if active
            else "The next stored high-impact event is outside the event-mode lead window."
        ),
    )
