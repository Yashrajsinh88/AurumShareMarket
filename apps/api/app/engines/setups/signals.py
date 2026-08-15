from __future__ import annotations

from decimal import Decimal

from app.engines.gold.schemas import Availability
from app.engines.india.schemas import BreadthLabel
from app.engines.market_structure.schemas import (
    BreakoutState,
    LiquidityEventType,
    LiquidityLevel,
    LiquidityStatus,
    MarketStructureSnapshot,
    MultiTimeframeState,
    StructureEventType,
)
from app.engines.setups.schemas import (
    SetupComponentKey,
    SetupDirection,
    SetupEvidence,
    SetupReferenceLevel,
    SetupType,
)


def _clamp(value: Decimal | int) -> int:
    return max(0, min(100, int(Decimal(value).quantize(Decimal("1")))))


def direction_from_state(
    structure: MultiTimeframeState | None,
    snapshot: MarketStructureSnapshot | None,
) -> tuple[SetupDirection, list[str]]:
    if structure is None or snapshot is None:
        return SetupDirection.NEUTRAL, ["Confirmed multi-timeframe structure is unavailable."]
    bullish = 0
    bearish = 0
    evidence: list[str] = []
    for label, value, weight in (
        ("higher timeframe", structure.higher_timeframe, 2),
        ("intraday", structure.intraday, 1),
        ("lower timeframe", structure.lower_timeframe, 1),
        ("external", snapshot.external_structure.value, 2),
        ("internal", snapshot.internal_structure.value, 1),
    ):
        if value in {"BULLISH", "RECOVERY"}:
            bullish += weight
            evidence.append(f"{label.title()} structure is {value.lower()}.")
        elif value in {"BEARISH", "PULLBACK"}:
            bearish += weight
            evidence.append(f"{label.title()} structure is {value.lower()}.")
    if snapshot.last_bos is not None:
        if snapshot.last_bos.event_type is StructureEventType.BULLISH_BOS:
            bullish += 2
        elif snapshot.last_bos.event_type is StructureEventType.BEARISH_BOS:
            bearish += 2
        evidence.append(f"Latest confirmed BOS is {snapshot.last_bos.event_type.value}.")
    if snapshot.breakout_state in {
        BreakoutState.BREAKOUT_CONFIRMED,
        BreakoutState.RETEST_HOLD,
    }:
        bullish += 2
    elif snapshot.breakout_state is BreakoutState.BREAKDOWN_CONFIRMED:
        bearish += 2
    if bullish - bearish >= 2:
        return SetupDirection.BULLISH, evidence
    if bearish - bullish >= 2:
        return SetupDirection.BEARISH, evidence
    evidence.append("Directional structure votes are conflicting or insufficient.")
    return SetupDirection.NEUTRAL, evidence


def structure_evidence(
    direction: SetupDirection,
    structure: MultiTimeframeState | None,
    snapshot: MarketStructureSnapshot | None,
) -> SetupEvidence:
    key = SetupComponentKey.STRUCTURE
    if structure is None or snapshot is None or not snapshot.available:
        return SetupEvidence(
            key=key,
            availability=Availability.UNAVAILABLE,
            rationale_codes=["STRUCTURE_UNAVAILABLE"],
            limitations=["Confirmed market structure is unavailable."],
        )
    values = (
        (structure.higher_timeframe, 2),
        (structure.intraday, 1),
        (structure.lower_timeframe, 1),
        (snapshot.external_structure.value, 2),
        (snapshot.internal_structure.value, 1),
    )
    aligned = (
        sum(weight for value, weight in values if value in {"BULLISH", "RECOVERY"})
        if direction is SetupDirection.BULLISH
        else sum(weight for value, weight in values if value in {"BEARISH", "PULLBACK"})
        if direction is SetupDirection.BEARISH
        else 0
    )
    conflicts = (
        sum(weight for value, weight in values if value in {"BEARISH", "PULLBACK"})
        if direction is SetupDirection.BULLISH
        else sum(weight for value, weight in values if value in {"BULLISH", "RECOVERY"})
        if direction is SetupDirection.BEARISH
        else sum(weight for _, weight in values)
    )
    score = _clamp(40 + aligned * 8 - conflicts * 8)
    return SetupEvidence(
        key=key,
        availability=Availability.AVAILABLE,
        score=score,
        evidence=[
            structure.summary,
            f"15-minute external/internal state is {snapshot.external_structure.value} / "
            f"{snapshot.internal_structure.value}.",
        ],
        rationale_codes=["CONFIRMED_MTF_STRUCTURE", f"DIRECTION_{direction.value}"],
    )


def _active_levels(
    snapshot: MarketStructureSnapshot, price: Decimal
) -> tuple[LiquidityLevel | None, LiquidityLevel | None]:
    active = [
        item
        for item in snapshot.liquidity_levels
        if item.status not in {LiquidityStatus.INVALIDATED, LiquidityStatus.FAILED_RECLAIM}
    ]
    above = [item for item in active if item.reference_price > price]
    below = [item for item in active if item.reference_price < price]
    return (
        min(above, key=lambda item: item.reference_price - price) if above else None,
        min(below, key=lambda item: price - item.reference_price) if below else None,
    )


def liquidity_and_location_evidence(
    *,
    direction: SetupDirection,
    snapshot: MarketStructureSnapshot | None,
    price: Decimal,
    location_key: SetupComponentKey,
) -> tuple[SetupEvidence, SetupEvidence, list[SetupReferenceLevel], list[str], list[str]]:
    liquidity_key = SetupComponentKey.LIQUIDITY
    if snapshot is None:
        unavailable = SetupEvidence(
            key=liquidity_key,
            availability=Availability.UNAVAILABLE,
            rationale_codes=["LIQUIDITY_UNAVAILABLE"],
            limitations=["Confirmed structural liquidity is unavailable."],
        )
        location = SetupEvidence(
            key=location_key,
            availability=Availability.UNAVAILABLE,
            rationale_codes=["LOCATION_UNAVAILABLE"],
            limitations=["Location cannot be assessed without confirmed liquidity."],
        )
        return unavailable, location, [], [], []
    above, below = _active_levels(snapshot, price)
    recent = snapshot.liquidity_events[-1] if snapshot.liquidity_events else None
    aligned_reclaim = bool(
        recent
        and recent.reclaimed
        and (
            (
                direction is SetupDirection.BULLISH
                and recent.event_type is LiquidityEventType.SELL_SIDE_SWEEP
            )
            or (
                direction is SetupDirection.BEARISH
                and recent.event_type is LiquidityEventType.BUY_SIDE_SWEEP
            )
        )
    )
    liquidity_score = (
        88 if aligned_reclaim else 65 if above and below else 52 if above or below else 35
    )
    liquidity_evidence_items = []
    if above:
        liquidity_evidence_items.append(
            f"Nearest confirmed liquidity above is {above.source_type.value} at "
            f"{above.reference_price}."
        )
    if below:
        liquidity_evidence_items.append(
            f"Nearest confirmed liquidity below is {below.source_type.value} at "
            f"{below.reference_price}."
        )
    if aligned_reclaim and recent:
        liquidity_evidence_items.append(f"Aligned confirmed event: {recent.event_type.value}.")
    liquidity = SetupEvidence(
        key=liquidity_key,
        availability=(Availability.AVAILABLE if above and below else Availability.PARTIAL),
        score=liquidity_score,
        evidence=liquidity_evidence_items,
        rationale_codes=["CONFIRMED_STRUCTURAL_LIQUIDITY"]
        + (["ALIGNED_RECLAIM"] if aligned_reclaim else []),
        limitations=(
            [] if above and below else ["Only one side of the structural liquidity map exists."]
        ),
    )
    references = [
        SetupReferenceLevel(
            label=item.source_type.value,
            value=item.reference_price,
            timeframe=item.timeframe,
            role=role,
            source_id=item.id,
        )
        for item, role in ((above, "UPSIDE"), (below, "DOWNSIDE"))
        if item is not None
    ]
    if above and below and price > 0:
        upside = above.reference_price - price
        downside = price - below.reference_price
        if direction is SetupDirection.BULLISH:
            reward, risk = upside, downside
        elif direction is SetupDirection.BEARISH:
            reward, risk = downside, upside
        else:
            reward, risk = Decimal(0), Decimal(1)
        ratio = reward / risk if risk > 0 else Decimal(0)
        location_score = _clamp(45 + (ratio - Decimal(1)) * Decimal(22))
        location_availability = Availability.AVAILABLE
        location_text = f"Two-sided structural room ratio is {ratio.quantize(Decimal('0.01'))}."
        location_limitations: list[str] = []
    else:
        location_score = 35
        location_availability = Availability.PARTIAL
        location_text = "Only one confirmed side is available for location assessment."
        location_limitations = ["Two-sided location risk cannot be measured."]
    location = SetupEvidence(
        key=location_key,
        availability=location_availability,
        score=location_score,
        evidence=[location_text],
        rationale_codes=["STRUCTURAL_LOCATION"],
        limitations=location_limitations,
    )
    confirmation = (
        [f"Confirmed acceptance above {above.source_type.value} at {above.reference_price}."]
        if direction is SetupDirection.BULLISH and above
        else [f"Confirmed acceptance below {below.source_type.value} at {below.reference_price}."]
        if direction is SetupDirection.BEARISH and below
        else []
    )
    invalidation = (
        [f"Acceptance below {below.source_type.value} at {below.reference_price}."]
        if direction is SetupDirection.BULLISH and below
        else [f"Acceptance above {above.source_type.value} at {above.reference_price}."]
        if direction is SetupDirection.BEARISH and above
        else []
    )
    return liquidity, location, references, confirmation, invalidation


def breakout_evidence(
    direction: SetupDirection, snapshot: MarketStructureSnapshot | None
) -> tuple[SetupEvidence, bool, SetupType]:
    key = SetupComponentKey.BREAKOUT_QUALITY
    if snapshot is None:
        return (
            SetupEvidence(
                key=key,
                availability=Availability.UNAVAILABLE,
                rationale_codes=["BREAKOUT_UNAVAILABLE"],
                limitations=["Breakout state is unavailable."],
            ),
            False,
            SetupType.STRUCTURE_WATCH,
        )
    event = snapshot.breakout_events[-1] if snapshot.breakout_events else None
    state = snapshot.breakout_state
    aligned = (
        direction is SetupDirection.BULLISH
        and state
        in {
            BreakoutState.BREAKOUT_PENDING,
            BreakoutState.BREAKOUT_CONFIRMED,
            BreakoutState.RETEST_PENDING,
            BreakoutState.RETEST_HOLD,
        }
    ) or (
        direction is SetupDirection.BEARISH
        and state
        in {
            BreakoutState.BREAKDOWN_PENDING,
            BreakoutState.BREAKDOWN_CONFIRMED,
            BreakoutState.RETEST_PENDING,
            BreakoutState.RETEST_HOLD,
        }
    )
    score = event.quality if event and aligned else 42 if state is BreakoutState.NONE else 25
    trigger = aligned and state in {
        BreakoutState.BREAKOUT_CONFIRMED,
        BreakoutState.BREAKDOWN_CONFIRMED,
        BreakoutState.RETEST_HOLD,
    }
    setup_type = (
        SetupType.BREAKOUT_CONTINUATION
        if direction is SetupDirection.BULLISH and aligned
        else SetupType.BREAKDOWN_CONTINUATION
        if direction is SetupDirection.BEARISH and aligned
        else SetupType.TREND_PULLBACK
        if direction is not SetupDirection.NEUTRAL
        else SetupType.STRUCTURE_WATCH
    )
    return (
        SetupEvidence(
            key=key,
            availability=Availability.AVAILABLE,
            score=score,
            evidence=[f"Current deterministic breakout state is {state.value}."],
            rationale_codes=["BREAKOUT_STATE", "ALIGNED" if aligned else "NOT_ALIGNED"],
            limitations=[] if event else ["No recent scored breakout event exists."],
        ),
        trigger,
        setup_type,
    )


def volume_evidence(
    *, direction: SetupDirection, volume_ratio: Decimal | None, price_change: Decimal | None
) -> SetupEvidence:
    key = SetupComponentKey.VOLUME
    if volume_ratio is None:
        return SetupEvidence(
            key=key,
            availability=Availability.UNAVAILABLE,
            rationale_codes=["VOLUME_UNAVAILABLE"],
            limitations=["A valid current-to-20-period volume ratio is unavailable."],
        )
    aligned = bool(
        price_change is not None
        and (
            (direction is SetupDirection.BULLISH and price_change > 0)
            or (direction is SetupDirection.BEARISH and price_change < 0)
        )
    )
    score = _clamp(45 + (volume_ratio - Decimal(1)) * Decimal(30) + (15 if aligned else -5))
    return SetupEvidence(
        key=key,
        availability=Availability.AVAILABLE,
        score=score,
        evidence=[
            f"Latest validated volume is {volume_ratio.quantize(Decimal('0.01'))}x its "
            "previous-20-observation average."
        ],
        rationale_codes=["RELATIVE_VOLUME", "PRICE_ALIGNED" if aligned else "PRICE_NOT_ALIGNED"],
    )


def relative_evidence(
    *, key: SetupComponentKey, direction: SetupDirection, score: int | None, label: str
) -> SetupEvidence:
    if score is None:
        return SetupEvidence(
            key=key,
            availability=Availability.UNAVAILABLE,
            rationale_codes=[f"{key.value.upper()}_UNAVAILABLE"],
            limitations=[f"{label} score is unavailable."],
        )
    aligned_score = score if direction is SetupDirection.BULLISH else 100 - score
    if direction is SetupDirection.NEUTRAL:
        aligned_score = 35
    return SetupEvidence(
        key=key,
        availability=Availability.AVAILABLE,
        score=aligned_score,
        evidence=[f"{label} directional alignment score is {aligned_score}/100."],
        rationale_codes=[f"{key.value.upper()}_ALIGNED"],
    )


def breadth_evidence(direction: SetupDirection, label: BreadthLabel) -> SetupEvidence:
    key = SetupComponentKey.MARKET_BREADTH
    if label is BreadthLabel.INSUFFICIENT_COVERAGE:
        return SetupEvidence(
            key=key,
            availability=Availability.UNAVAILABLE,
            rationale_codes=["BREADTH_INSUFFICIENT"],
            limitations=["Configured-universe breadth coverage is insufficient."],
        )
    bullish_scores = {
        BreadthLabel.STRONG: 88,
        BreadthLabel.POSITIVE: 70,
        BreadthLabel.MIXED: 45,
        BreadthLabel.WEAK: 28,
        BreadthLabel.VERY_WEAK: 15,
    }
    score = bullish_scores[label]
    if direction is SetupDirection.BEARISH:
        score = 100 - score
    elif direction is SetupDirection.NEUTRAL:
        score = 35
    return SetupEvidence(
        key=key,
        availability=Availability.AVAILABLE,
        score=score,
        evidence=[f"Configured-universe breadth is {label.value}."],
        rationale_codes=["BREADTH_DIRECTION_ALIGNMENT"],
    )


def contextual_evidence(
    *,
    key: SetupComponentKey,
    score: int | None,
    evidence: str,
    unavailable_reason: str,
    partial: bool = False,
) -> SetupEvidence:
    if score is None:
        return SetupEvidence(
            key=key,
            availability=Availability.UNAVAILABLE,
            rationale_codes=[f"{key.value.upper()}_UNAVAILABLE"],
            limitations=[unavailable_reason],
        )
    return SetupEvidence(
        key=key,
        availability=Availability.PARTIAL if partial else Availability.AVAILABLE,
        score=_clamp(score),
        evidence=[evidence],
        rationale_codes=[f"{key.value.upper()}_OBSERVED"],
        limitations=[unavailable_reason] if partial else [],
    )
