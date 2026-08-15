from __future__ import annotations

from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal

from app.engines.gold.schemas import Availability
from app.engines.setups.schemas import (
    SetupAction,
    SetupAssessmentInput,
    SetupCandidate,
    SetupComponentKey,
    SetupComponentScore,
    SetupDirection,
    SetupScoringProfile,
    SetupStatus,
)
from app.engines.setups.version import SETUP_SCANNER_ENGINE_VERSION
from app.schemas.common import DataQuality

COMPONENT_LABELS: dict[SetupComponentKey, str] = {
    SetupComponentKey.STRUCTURE: "Structure",
    SetupComponentKey.VOLUME: "Volume",
    SetupComponentKey.LIQUIDITY: "Liquidity",
    SetupComponentKey.RELATIVE_STRENGTH: "Relative strength",
    SetupComponentKey.SECTOR: "Sector",
    SetupComponentKey.MARKET_BREADTH: "Market breadth",
    SetupComponentKey.NEWS: "News risk",
    SetupComponentKey.LOCATION_RISK: "Location / risk",
    SetupComponentKey.FLOW: "Flow",
    SetupComponentKey.MACRO: "Macro",
    SetupComponentKey.BREAKOUT_QUALITY: "Breakout quality",
    SetupComponentKey.SESSION_CONTEXT: "Session context",
    SetupComponentKey.NEWS_EVENTS: "News / events",
    SetupComponentKey.LOCATION: "Location",
}

ACTIVE_STATUSES = {SetupStatus.READY, SetupStatus.FORMING, SetupStatus.WAIT}


def _component_scores(
    assessment: SetupAssessmentInput, profile: SetupScoringProfile
) -> tuple[list[SetupComponentScore], int, int]:
    components: list[SetupComponentScore] = []
    total = Decimal(0)
    completeness = 0
    for key, weight in profile.weights.items():
        item = assessment.evidence.get(key)
        raw_score = item.score if item is not None else None
        availability = item.availability if item is not None else Availability.UNAVAILABLE
        points = (
            (Decimal(raw_score) * Decimal(weight) / Decimal(100)).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP
            )
            if raw_score is not None and availability is not Availability.UNAVAILABLE
            else Decimal(0)
        )
        if raw_score is not None and availability is not Availability.UNAVAILABLE:
            completeness += weight
        total += points
        components.append(
            SetupComponentScore(
                key=key,
                label=COMPONENT_LABELS[key],
                weight=weight,
                availability=availability,
                raw_score=raw_score,
                weighted_points=points,
                evidence=item.evidence if item is not None else [],
                rationale_codes=item.rationale_codes if item is not None else ["MISSING_INPUT"],
                limitations=(
                    item.limitations
                    if item is not None
                    else [f"{COMPONENT_LABELS[key]} evidence is unavailable."]
                ),
            )
        )
    quality = int(total.quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    return components, quality, completeness


def _critical_available(components: list[SetupComponentScore]) -> bool:
    by_key = {item.key: item for item in components}
    return all(
        by_key[key].raw_score is not None
        and by_key[key].availability is not Availability.UNAVAILABLE
        for key in (SetupComponentKey.STRUCTURE, SetupComponentKey.LIQUIDITY)
    )


def _normal_status(
    assessment: SetupAssessmentInput,
    profile: SetupScoringProfile,
    components: list[SetupComponentScore],
    quality: int,
    completeness: int,
) -> SetupStatus:
    eligible = (
        assessment.direction is not SetupDirection.NEUTRAL
        and assessment.quality not in {DataQuality.INVALID, DataQuality.UNAVAILABLE}
        and completeness >= profile.minimum_completeness
        and _critical_available(components)
        and not assessment.high_event_risk
    )
    if eligible and quality >= profile.ready_threshold and assessment.trigger_confirmed:
        return SetupStatus.READY
    if eligible and quality >= profile.forming_threshold:
        return SetupStatus.FORMING
    return SetupStatus.WAIT


def _action(status: SetupStatus, direction: SetupDirection, enabled: bool) -> SetupAction | None:
    if not enabled:
        return None
    if status is SetupStatus.READY and direction is SetupDirection.BULLISH:
        return SetupAction.BUY_CANDIDATE
    if status is SetupStatus.READY and direction is SetupDirection.BEARISH:
        return SetupAction.SELL_CANDIDATE
    if status is SetupStatus.FORMING:
        return SetupAction.SETUP_FORMING
    if status is SetupStatus.WAIT:
        return SetupAction.WAIT
    return SetupAction.NO_SETUP


def _counter_thesis(direction: SetupDirection, evidence: list[str]) -> str:
    if evidence:
        return " ".join(evidence[:2])
    if direction is SetupDirection.BULLISH:
        return "Loss of confirmed downside structure would weaken the bullish thesis."
    if direction is SetupDirection.BEARISH:
        return "Acceptance above confirmed overhead structure would weaken the bearish thesis."
    return "Conflicting directional evidence prevents a reliable thesis."


def score_setup(
    *,
    candidate_id: str,
    assessment: SetupAssessmentInput,
    profile: SetupScoringProfile,
    action_labels_enabled: bool,
    previous: SetupCandidate | None = None,
) -> SetupCandidate:
    if assessment.market is not profile.market:
        raise ValueError("assessment market does not match scoring profile")
    components, quality, completeness = _component_scores(assessment, profile)
    status = _normal_status(assessment, profile, components, quality, completeness)
    detected_at = assessment.as_of
    expires_at = assessment.as_of + timedelta(minutes=profile.horizon_minutes)
    terminal_reason: str | None = None
    same_thesis = (
        previous is not None
        and previous.direction is assessment.direction
        and previous.setup_type is assessment.setup_type
        and previous.status in ACTIVE_STATUSES
    )
    if same_thesis and previous is not None:
        detected_at = previous.detected_at
        expires_at = previous.expires_at
        if assessment.as_of >= previous.expires_at:
            status = SetupStatus.EXPIRED
            terminal_reason = "The configured setup horizon elapsed before fresh confirmation."
    elif (
        previous is not None
        and previous.status in ACTIVE_STATUSES
        and previous.direction is not SetupDirection.NEUTRAL
        and assessment.direction is not SetupDirection.NEUTRAL
        and previous.direction is not assessment.direction
    ):
        status = SetupStatus.INVALIDATED
        terminal_reason = (
            f"The prior {previous.direction.value.lower()} thesis was invalidated by a "
            f"confirmed {assessment.direction.value.lower()} evidence shift."
        )

    ranked_components = sorted(
        (item for item in components if item.raw_score is not None),
        key=lambda item: (-item.weighted_points, item.key.value),
    )
    why = [statement for item in ranked_components for statement in item.evidence[:1]][:5]
    limitations = list(
        dict.fromkeys(
            assessment.limitations
            + [limitation for item in components for limitation in item.limitations]
        )
    )
    return SetupCandidate(
        id=candidate_id,
        symbol=assessment.symbol,
        display_name=assessment.display_name,
        market=assessment.market,
        as_of=assessment.as_of,
        detected_at=detected_at,
        expires_at=expires_at,
        engine_version=SETUP_SCANNER_ENGINE_VERSION,
        scoring_profile=profile.name,
        setup_type=assessment.setup_type,
        direction=assessment.direction,
        status=status,
        action_label=_action(status, assessment.direction, action_labels_enabled),
        setup_quality=quality,
        evidence_completeness=completeness,
        price=assessment.price,
        components=components,
        why=why,
        confirmation=assessment.confirmation,
        invalidation=assessment.invalidation,
        reference_levels=assessment.reference_levels,
        risks=assessment.risks,
        counter_thesis=_counter_thesis(assessment.direction, assessment.counter_evidence),
        counter_evidence=assessment.counter_evidence,
        limitations=limitations,
        terminal_reason=terminal_reason,
        freshness=assessment.freshness,
        quality=assessment.quality,
        input_versions=assessment.input_versions,
    )
