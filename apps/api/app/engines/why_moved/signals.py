from __future__ import annotations

from decimal import Decimal

from app.engines.market_structure.schemas import (
    BreakoutEvent,
    LiquidityEvent,
    StructureEvent,
)
from app.engines.why_moved.schemas import (
    AttributionEvidenceCandidate,
    AttributionPriceMove,
    AttributionTimelineEvent,
    EvidenceDirection,
    EvidenceRole,
    EvidenceType,
    MoveDirection,
)
from app.schemas.common import DataQuality


def _decimal_text(value: Decimal) -> str:
    return format(value.normalize(), "f")


def alignment(
    evidence_direction: MoveDirection, move_direction: MoveDirection
) -> EvidenceDirection:
    if evidence_direction is MoveDirection.FLAT or move_direction is MoveDirection.FLAT:
        return EvidenceDirection.NEUTRAL
    return (
        EvidenceDirection.SUPPORTS_MOVE
        if evidence_direction is move_direction
        else EvidenceDirection.CONFLICTS_MOVE
    )


def technical_evidence(
    price_move: AttributionPriceMove,
    structure_events: list[StructureEvent],
    liquidity_events: list[LiquidityEvent],
    breakout_events: list[BreakoutEvent],
) -> tuple[list[AttributionEvidenceCandidate], list[AttributionTimelineEvent]]:
    evidence: list[AttributionEvidenceCandidate] = []
    timeline: list[AttributionTimelineEvent] = []
    for structure_event in structure_events:
        event_direction = (
            MoveDirection.UP
            if structure_event.event_type.value.startswith("BULLISH")
            else MoveDirection.DOWN
        )
        title = (
            f"{structure_event.event_type.value.replace('_', ' ').title()} "
            f"on {structure_event.timeframe.value}"
        )
        detail = (
            f"A close at {_decimal_text(structure_event.break_close)} confirmed a break of "
            f"{_decimal_text(structure_event.broken_level)}; the event quality was "
            f"{structure_event.quality}/100."
        )
        candidate = AttributionEvidenceCandidate(
            id=f"structure:{structure_event.id}",
            evidence_type=EvidenceType.STRUCTURE,
            role=EvidenceRole.TECHNICAL,
            title=title,
            detail=detail,
            direction=alignment(event_direction, price_move.direction),
            score=structure_event.quality,
            observed_at=structure_event.confirmed_at,
            source="market_structure_engine",
            source_reference=structure_event.id,
            quality=DataQuality.VALID,
            values={
                "timeframe": structure_event.timeframe.value,
                "level": _decimal_text(structure_event.broken_level),
                "close": _decimal_text(structure_event.break_close),
            },
            rationale_codes=["CONFIRMED_STRUCTURE_BREAK", "CONFIRMATION_TIME_USED"],
        )
        evidence.append(candidate)
        timeline.append(
            AttributionTimelineEvent(
                id=f"timeline:{candidate.id}",
                occurred_at=structure_event.confirmed_at,
                event_type=EvidenceType.STRUCTURE,
                title=title,
                detail=detail,
                source="market_structure_engine",
                evidence_id=candidate.id,
                importance=structure_event.quality,
                quality=DataQuality.VALID,
            )
        )

    for liquidity_event in liquidity_events:
        if liquidity_event.event_type.value == "SELL_SIDE_SWEEP":
            event_direction = MoveDirection.UP
        elif liquidity_event.event_type.value == "BUY_SIDE_SWEEP":
            event_direction = MoveDirection.DOWN
        elif "LOW" in liquidity_event.level_type.value:
            event_direction = MoveDirection.UP
        elif "HIGH" in liquidity_event.level_type.value:
            event_direction = MoveDirection.DOWN
        else:
            event_direction = MoveDirection.FLAT
        title = (
            f"{liquidity_event.event_type.value.replace('_', ' ').title()} "
            f"at {_decimal_text(liquidity_event.level)}"
        )
        detail = (
            f"{liquidity_event.level_type.value} liquidity was tested to "
            f"{_decimal_text(liquidity_event.extreme)}; reclaimed={liquidity_event.reclaimed} "
            f"and strength={liquidity_event.strength}/100."
        )
        candidate = AttributionEvidenceCandidate(
            id=f"liquidity:{liquidity_event.id}",
            evidence_type=EvidenceType.LIQUIDITY,
            role=EvidenceRole.TECHNICAL,
            title=title,
            detail=detail,
            direction=alignment(event_direction, price_move.direction),
            score=liquidity_event.strength,
            observed_at=liquidity_event.confirmed_at,
            source="liquidity_engine",
            source_reference=liquidity_event.id,
            quality=DataQuality.VALID,
            values={
                "timeframe": liquidity_event.timeframe.value,
                "level": _decimal_text(liquidity_event.level),
                "extreme": _decimal_text(liquidity_event.extreme),
                "reclaimed": liquidity_event.reclaimed,
            },
            rationale_codes=["CONFIRMED_LIQUIDITY_EVENT", "CONFIRMATION_TIME_USED"],
        )
        evidence.append(candidate)
        timeline.append(
            AttributionTimelineEvent(
                id=f"timeline:{candidate.id}",
                occurred_at=liquidity_event.confirmed_at,
                event_type=EvidenceType.LIQUIDITY,
                title=title,
                detail=detail,
                source="liquidity_engine",
                evidence_id=candidate.id,
                importance=liquidity_event.strength,
                quality=DataQuality.VALID,
            )
        )

    breakout_directions = {
        "BREAKOUT_CONFIRMED": MoveDirection.UP,
        "RETEST_HOLD": MoveDirection.UP,
        "FAILED_BREAKDOWN": MoveDirection.UP,
        "BREAKDOWN_CONFIRMED": MoveDirection.DOWN,
        "FAILED_BREAKOUT": MoveDirection.DOWN,
        "RETEST_FAIL": MoveDirection.DOWN,
    }
    for breakout_event in breakout_events:
        event_direction = breakout_directions.get(breakout_event.state.value, MoveDirection.FLAT)
        title = (
            f"{breakout_event.state.value.replace('_', ' ').title()} "
            f"on {breakout_event.timeframe.value}"
        )
        detail = (
            f"Price closed at {_decimal_text(breakout_event.close)} around structural level "
            f"{_decimal_text(breakout_event.level)}; Breakout Quality was "
            f"{breakout_event.quality}/100, "
            "not a success probability."
        )
        candidate = AttributionEvidenceCandidate(
            id=f"breakout:{breakout_event.id}",
            evidence_type=EvidenceType.BREAKOUT,
            role=EvidenceRole.TECHNICAL,
            title=title,
            detail=detail,
            direction=alignment(event_direction, price_move.direction),
            score=breakout_event.quality,
            observed_at=breakout_event.confirmed_at,
            source="breakout_engine",
            source_reference=breakout_event.id,
            quality=DataQuality.VALID,
            values={
                "timeframe": breakout_event.timeframe.value,
                "level": _decimal_text(breakout_event.level),
                "close": _decimal_text(breakout_event.close),
                "breakout_quality": breakout_event.quality,
            },
            rationale_codes=["DETERMINISTIC_BREAKOUT_STATE", "NOT_PROBABILITY"],
        )
        evidence.append(candidate)
        timeline.append(
            AttributionTimelineEvent(
                id=f"timeline:{candidate.id}",
                occurred_at=breakout_event.confirmed_at,
                event_type=EvidenceType.BREAKOUT,
                title=title,
                detail=detail,
                source="breakout_engine",
                evidence_id=candidate.id,
                importance=breakout_event.quality,
                quality=DataQuality.VALID,
            )
        )
    return evidence, timeline


def volume_evidence(
    price_move: AttributionPriceMove,
    expansion_ratio: Decimal,
) -> AttributionEvidenceCandidate | None:
    ratio = price_move.volume_ratio
    if ratio is None:
        return None
    if ratio >= expansion_ratio:
        direction = EvidenceDirection.SUPPORTS_MOVE
        score = min(85, round(55 + float(ratio - Decimal(1)) * 40))
        title = "Above-baseline trading volume"
        detail = (
            f"Average candle volume was {ratio:.2f}x its preceding-window baseline. "
            "This confirms participation, not buyer/seller identity."
        )
        codes = ["VOLUME_EXPANSION", "NO_DIRECTIONAL_FLOW_CLAIM"]
    elif ratio <= Decimal("0.75"):
        direction = EvidenceDirection.CONFLICTS_MOVE
        score = min(75, round(50 + float(Decimal(1) - ratio) * 40))
        title = "Below-baseline trading volume"
        detail = (
            f"Average candle volume was only {ratio:.2f}x its preceding-window baseline, "
            "which weakens participation evidence."
        )
        codes = ["VOLUME_CONTRACTION"]
    else:
        return None
    return AttributionEvidenceCandidate(
        id=f"volume:{price_move.end_at.isoformat()}",
        evidence_type=EvidenceType.VOLUME,
        role=EvidenceRole.FLOW,
        title=title,
        detail=detail,
        direction=direction,
        score=score,
        observed_at=price_move.end_at,
        source=price_move.source,
        quality=price_move.quality,
        values={"volume_ratio": str(ratio)},
        rationale_codes=codes,
    )
