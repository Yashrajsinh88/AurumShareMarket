from __future__ import annotations

from decimal import Decimal

from app.engines.gold.schemas import Availability, EvidenceQuality
from app.engines.why_moved.schemas import (
    AttributionCapability,
    AttributionEvidenceCandidate,
    AttributionPriceMove,
    AttributionTimelineEvent,
    AttributionWindow,
    ClaimLanguage,
    EvidenceCategory,
    EvidenceDirection,
    EvidenceRole,
    RankedAttributionEvidence,
    WhyMovedAttribution,
)
from app.engines.why_moved.version import WHY_MOVED_ENGINE_VERSION


def _format_percent(value: Decimal) -> str:
    numeric = float(value)
    digits = 4 if 0 < abs(numeric) < 0.01 else 2
    return f"{abs(numeric):.{digits}f}"


def _completeness(capabilities: list[AttributionCapability]) -> int:
    total = sum(item.weight for item in capabilities)
    if total <= 0:
        return 0
    earned = sum(
        item.weight * (1 if item.availability is Availability.AVAILABLE else 0.5)
        for item in capabilities
        if item.availability is not Availability.UNAVAILABLE
    )
    return round(earned / total * 100)


def _ranked(
    candidate: AttributionEvidenceCandidate,
    rank: int,
    category: EvidenceCategory,
) -> RankedAttributionEvidence:
    language = {
        EvidenceCategory.PRIMARY_DRIVER: ClaimLanguage.MOST_CONSISTENT_WITH,
        EvidenceCategory.SUPPORTING_DRIVER: ClaimLanguage.SUPPORTING_FACTOR,
        EvidenceCategory.TECHNICAL_AMPLIFIER: ClaimLanguage.TECHNICAL_AMPLIFIER,
        EvidenceCategory.FLOW: ClaimLanguage.LIKELY_CONTRIBUTOR,
        EvidenceCategory.CONFLICTING_EVIDENCE: ClaimLanguage.CONFLICTING_EVIDENCE,
    }[category]
    return RankedAttributionEvidence(
        id=candidate.id,
        rank=rank,
        category=category,
        claim_language=language,
        evidence_type=candidate.evidence_type,
        title=candidate.title,
        detail=candidate.detail,
        direction=candidate.direction,
        score=candidate.score,
        observed_at=candidate.observed_at,
        source=candidate.source,
        source_reference=candidate.source_reference,
        quality=candidate.quality,
        values=candidate.values,
        rationale_codes=candidate.rationale_codes,
        limitations=candidate.limitations,
    )


def build_attribution(
    *,
    symbol: str,
    display_name: str,
    window: AttributionWindow,
    price_move: AttributionPriceMove,
    evidence: list[AttributionEvidenceCandidate],
    timeline: list[AttributionTimelineEvent],
    capabilities: list[AttributionCapability],
    limitations: list[str],
    input_versions: dict[str, str],
    primary_threshold: int,
    high_confidence_threshold: int,
    medium_confidence_threshold: int,
) -> WhyMovedAttribution:
    ordered = sorted(evidence, key=lambda item: (-item.score, item.observed_at, item.id))
    ranks = {item.id: rank for rank, item in enumerate(ordered, start=1)}
    driver_candidates = [
        item
        for item in ordered
        if item.role is EvidenceRole.DRIVER
        and item.direction is EvidenceDirection.SUPPORTS_MOVE
        and item.score >= primary_threshold
    ]
    primary_candidate = driver_candidates[0] if driver_candidates else None
    primary = (
        _ranked(
            primary_candidate,
            ranks[primary_candidate.id],
            EvidenceCategory.PRIMARY_DRIVER,
        )
        if primary_candidate is not None
        else None
    )

    supporting: list[RankedAttributionEvidence] = []
    technical: list[RankedAttributionEvidence] = []
    flow: list[RankedAttributionEvidence] = []
    conflicting: list[RankedAttributionEvidence] = []
    for item in ordered:
        if primary_candidate is not None and item.id == primary_candidate.id:
            continue
        if item.direction is EvidenceDirection.CONFLICTS_MOVE:
            conflicting.append(_ranked(item, ranks[item.id], EvidenceCategory.CONFLICTING_EVIDENCE))
        elif item.direction is EvidenceDirection.SUPPORTS_MOVE:
            if item.role is EvidenceRole.TECHNICAL:
                technical.append(
                    _ranked(item, ranks[item.id], EvidenceCategory.TECHNICAL_AMPLIFIER)
                )
            elif item.role is EvidenceRole.FLOW:
                flow.append(_ranked(item, ranks[item.id], EvidenceCategory.FLOW))
            else:
                supporting.append(_ranked(item, ranks[item.id], EvidenceCategory.SUPPORTING_DRIVER))

    completeness = _completeness(capabilities)
    strongest = primary.score if primary is not None else (ordered[0].score if ordered else 0)
    confidence = round(strongest * 0.6 + completeness * 0.4)
    if primary is None:
        confidence = min(confidence, 49)
    if primary is not None and confidence >= high_confidence_threshold:
        evidence_quality = EvidenceQuality.HIGH
    elif primary is not None and confidence >= medium_confidence_threshold:
        evidence_quality = EvidenceQuality.MEDIUM
    elif evidence:
        evidence_quality = EvidenceQuality.LOW
    else:
        evidence_quality = EvidenceQuality.INSUFFICIENT
    availability = (
        Availability.AVAILABLE
        if all(item.availability is Availability.AVAILABLE for item in capabilities)
        else Availability.PARTIAL
    )
    move_label = price_move.direction.value.lower()
    formatted_move = _format_percent(price_move.percent_change)
    summary = (
        f"{display_name} moved {move_label} {formatted_move}% in the "
        f"selected window. The move is most consistent with {primary.title.lower()}."
        if primary is not None
        else f"{display_name} moved {move_label} {formatted_move}% in the "
        "selected window, but no evidence-backed primary driver can be identified from the "
        "available feeds. Technical market events are shown separately."
    )
    capability_limitations = [
        item.reason
        for item in capabilities
        if item.availability is not Availability.AVAILABLE and item.reason
    ]
    return WhyMovedAttribution(
        symbol=symbol,
        display_name=display_name,
        as_of=price_move.end_at,
        window=window,
        window_start=price_move.start_at,
        engine_version=WHY_MOVED_ENGINE_VERSION,
        availability=availability,
        price_move=price_move,
        primary_driver=primary,
        supporting_drivers=supporting,
        technical_amplifiers=technical,
        flow_evidence=flow,
        conflicting_evidence=conflicting,
        timeline=sorted(timeline, key=lambda item: (item.occurred_at, item.id)),
        evidence_quality=evidence_quality,
        attribution_confidence=confidence,
        evidence_completeness=completeness,
        summary=summary,
        disclaimer=(
            "This ranks evidence that is temporally and directionally consistent with the move. "
            "It does not prove a single cause."
        ),
        capabilities=capabilities,
        limitations=list(dict.fromkeys([*limitations, *capability_limitations])),
        input_versions=input_versions,
    )
