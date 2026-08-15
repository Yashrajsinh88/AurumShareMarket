from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

from app.engines.gold.schemas import Availability, EvidenceQuality
from app.engines.why_moved.ranking import build_attribution
from app.engines.why_moved.schemas import (
    AttributionCapability,
    AttributionEvidenceCandidate,
    AttributionPriceMove,
    AttributionWindow,
    EvidenceDirection,
    EvidenceRole,
    EvidenceType,
    MoveDirection,
)
from app.schemas.common import DataQuality, Freshness, Timeframe

AS_OF = datetime(2026, 8, 15, 10, tzinfo=UTC)


def price_move() -> AttributionPriceMove:
    return AttributionPriceMove(
        start_at=datetime(2026, 8, 15, 9, tzinfo=UTC),
        end_at=AS_OF,
        start_price=Decimal("100"),
        end_price=Decimal("101"),
        absolute_change=Decimal("1"),
        percent_change=Decimal("1"),
        direction=MoveDirection.UP,
        high=Decimal("101.5"),
        low=Decimal("99.8"),
        candle_count=12,
        volume_ratio=Decimal("1.3"),
        timeframe=Timeframe.M5,
        source="fixture",
        freshness=Freshness.HISTORICAL,
        quality=DataQuality.VALID,
    )


def candidate(
    identifier: str,
    role: EvidenceRole,
    score: int,
    direction: EvidenceDirection = EvidenceDirection.SUPPORTS_MOVE,
) -> AttributionEvidenceCandidate:
    return AttributionEvidenceCandidate(
        id=identifier,
        evidence_type=EvidenceType.NEWS if role is EvidenceRole.DRIVER else EvidenceType.STRUCTURE,
        role=role,
        title=identifier.replace("-", " "),
        detail="Chronology-safe fixture evidence.",
        direction=direction,
        score=score,
        observed_at=AS_OF,
        source="fixture",
        quality=DataQuality.VALID,
    )


def capabilities() -> list[AttributionCapability]:
    return [
        AttributionCapability(
            capability="PRICE",
            availability=Availability.AVAILABLE,
            weight=50,
            source="fixture",
            freshness=Freshness.HISTORICAL,
            quality=DataQuality.VALID,
        ),
        AttributionCapability(
            capability="NEWS",
            availability=Availability.UNAVAILABLE,
            weight=50,
            reason="No authorized news source.",
        ),
    ]


def test_primary_driver_requires_driver_evidence_and_threshold() -> None:
    attribution = build_attribution(
        symbol="XAUUSD",
        display_name="Gold",
        window=AttributionWindow.H1,
        price_move=price_move(),
        evidence=[
            candidate("technical-breakout", EvidenceRole.TECHNICAL, 95),
            candidate("news-event", EvidenceRole.DRIVER, 82),
            candidate(
                "weekly-resistance",
                EvidenceRole.TECHNICAL,
                70,
                EvidenceDirection.CONFLICTS_MOVE,
            ),
        ],
        timeline=[],
        capabilities=capabilities(),
        limitations=[],
        input_versions={},
        primary_threshold=70,
        high_confidence_threshold=80,
        medium_confidence_threshold=60,
    )

    assert attribution.primary_driver is not None
    assert attribution.primary_driver.id == "news-event"
    assert attribution.primary_driver.rank == 2
    assert attribution.technical_amplifiers[0].id == "technical-breakout"
    assert attribution.conflicting_evidence[0].id == "weekly-resistance"
    assert attribution.evidence_completeness == 50
    assert attribution.availability is Availability.PARTIAL
    assert "does not prove a single cause" in attribution.disclaimer


def test_technical_evidence_cannot_be_promoted_to_primary_driver() -> None:
    attribution = build_attribution(
        symbol="XAUUSD",
        display_name="Gold",
        window=AttributionWindow.H1,
        price_move=price_move(),
        evidence=[candidate("technical-breakout", EvidenceRole.TECHNICAL, 98)],
        timeline=[],
        capabilities=capabilities(),
        limitations=[],
        input_versions={},
        primary_threshold=70,
        high_confidence_threshold=80,
        medium_confidence_threshold=60,
    )

    assert attribution.primary_driver is None
    assert attribution.evidence_quality is EvidenceQuality.LOW
    assert attribution.attribution_confidence <= 49
    assert "no evidence-backed primary driver" in attribution.summary
