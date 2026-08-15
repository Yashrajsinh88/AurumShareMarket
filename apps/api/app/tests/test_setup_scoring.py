from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

from app.engines.gold.schemas import Availability
from app.engines.market_structure.schemas import (
    BreakoutState,
    ExternalStructure,
    InternalStructure,
    MarketStructureSnapshot,
    MultiTimeframeState,
    RegimeType,
)
from app.engines.setups.profiles import build_profiles
from app.engines.setups.schemas import (
    SetupAction,
    SetupAssessmentInput,
    SetupComponentKey,
    SetupDirection,
    SetupEvidence,
    SetupMarket,
    SetupStatus,
    SetupType,
)
from app.engines.setups.scoring import score_setup
from app.engines.setups.signals import direction_from_state, structure_evidence
from app.schemas.common import DataQuality, Freshness, Timeframe

AS_OF = datetime(2026, 8, 15, 8, tzinfo=UTC)
GOLD_WEIGHTS = {
    "structure": 20,
    "liquidity": 15,
    "flow": 15,
    "macro": 15,
    "breakout_quality": 10,
    "session_context": 10,
    "news_events": 10,
    "location": 5,
}
INDIA_WEIGHTS = {
    "structure": 20,
    "volume": 15,
    "liquidity": 10,
    "relative_strength": 15,
    "sector": 10,
    "market_breadth": 10,
    "news": 10,
    "location_risk": 10,
}
PROFILES = build_profiles(
    gold_weights=GOLD_WEIGHTS,
    india_weights=INDIA_WEIGHTS,
    ready_threshold=80,
    forming_threshold=65,
    minimum_completeness=60,
    gold_horizon_minutes=360,
    india_horizon_minutes=1440,
)


def assessment(
    *,
    score: int = 90,
    trigger: bool = True,
    direction: SetupDirection = SetupDirection.BULLISH,
    missing: set[SetupComponentKey] | None = None,
    as_of: datetime = AS_OF,
) -> SetupAssessmentInput:
    missing = missing or set()
    evidence = {
        key: SetupEvidence(
            key=key,
            availability=(Availability.UNAVAILABLE if key in missing else Availability.AVAILABLE),
            score=None if key in missing else score,
            evidence=[] if key in missing else [f"Deterministic {key.value} evidence."],
            limitations=[f"{key.value} unavailable"] if key in missing else [],
        )
        for key in PROFILES[SetupMarket.INDIA].weights
    }
    return SetupAssessmentInput(
        symbol="RELIANCE",
        display_name="Reliance Industries",
        market=SetupMarket.INDIA,
        as_of=as_of,
        price=Decimal("2900"),
        direction=direction,
        setup_type=SetupType.BREAKOUT_CONTINUATION,
        evidence=evidence,
        trigger_confirmed=trigger,
        confirmation=["15-minute close accepted above confirmed resistance."],
        invalidation=["15-minute acceptance below confirmed support."],
        counter_evidence=["A failure back below confirmed support would weaken the thesis."],
        freshness=Freshness.HISTORICAL,
        quality=DataQuality.VALID,
        input_versions={"structure": "2.0.0", "india": "4.0.0"},
    )


def test_transparent_score_ready_and_action_label_gate() -> None:
    disabled = score_setup(
        candidate_id="candidate",
        assessment=assessment(),
        profile=PROFILES[SetupMarket.INDIA],
        action_labels_enabled=False,
    )
    enabled = score_setup(
        candidate_id="candidate",
        assessment=assessment(),
        profile=PROFILES[SetupMarket.INDIA],
        action_labels_enabled=True,
    )
    assert disabled.setup_quality == 90
    assert disabled.evidence_completeness == 100
    assert disabled.status is SetupStatus.READY
    assert disabled.action_label is None
    assert enabled.action_label is SetupAction.BUY_CANDIDATE
    assert sum(item.weight for item in disabled.components) == 100
    assert sum(item.weighted_points for item in disabled.components) == Decimal("90.00")


def test_forming_wait_and_missing_evidence_are_not_renormalized() -> None:
    forming = score_setup(
        candidate_id="candidate",
        assessment=assessment(score=72, trigger=False),
        profile=PROFILES[SetupMarket.INDIA],
        action_labels_enabled=False,
    )
    missing = score_setup(
        candidate_id="candidate",
        assessment=assessment(
            missing={
                SetupComponentKey.STRUCTURE,
                SetupComponentKey.LIQUIDITY,
                SetupComponentKey.NEWS,
            }
        ),
        profile=PROFILES[SetupMarket.INDIA],
        action_labels_enabled=False,
    )
    assert forming.status is SetupStatus.FORMING
    assert missing.status is SetupStatus.WAIT
    assert missing.evidence_completeness == 60
    assert missing.setup_quality == 54
    assert (
        next(
            item for item in missing.components if item.key is SetupComponentKey.STRUCTURE
        ).weighted_points
        == 0
    )


def test_direction_flip_invalidates_and_horizon_expires_deterministically() -> None:
    previous = score_setup(
        candidate_id="candidate",
        assessment=assessment(score=85, trigger=False),
        profile=PROFILES[SetupMarket.INDIA],
        action_labels_enabled=False,
    )
    flipped = score_setup(
        candidate_id="candidate",
        assessment=assessment(direction=SetupDirection.BEARISH, as_of=AS_OF + timedelta(minutes=5)),
        profile=PROFILES[SetupMarket.INDIA],
        action_labels_enabled=False,
        previous=previous,
    )
    expired_input = assessment(as_of=previous.expires_at)
    expired = score_setup(
        candidate_id="candidate",
        assessment=expired_input,
        profile=PROFILES[SetupMarket.INDIA],
        action_labels_enabled=False,
        previous=previous,
    )
    assert flipped.status is SetupStatus.INVALIDATED
    assert "prior bullish thesis" in (flipped.terminal_reason or "")
    assert expired.status is SetupStatus.EXPIRED
    assert (
        score_setup(
            candidate_id="candidate",
            assessment=expired_input,
            profile=PROFILES[SetupMarket.INDIA],
            action_labels_enabled=False,
            previous=previous,
        )
        == expired
    )


def test_confirmed_structure_direction_and_score_are_deterministic() -> None:
    mtf = MultiTimeframeState(
        instrument="RELIANCE",
        as_of=AS_OF,
        engine_version="2.0.0",
        structure={Timeframe.H4: "BULLISH", Timeframe.M15: "PULLBACK"},
        higher_timeframe="BULLISH",
        intraday="PULLBACK",
        lower_timeframe="RECOVERY",
        alignment="PARTIAL",
        summary="Higher-timeframe structure remains bullish while intraday corrects.",
        freshness=Freshness.HISTORICAL,
        data_quality=DataQuality.VALID,
    )
    snapshot = MarketStructureSnapshot(
        instrument="RELIANCE",
        timeframe=Timeframe.M15,
        as_of=AS_OF,
        engine_version="2.0.0",
        profile="INDIA_EQUITY",
        external_structure=ExternalStructure.BULLISH,
        internal_structure=InternalStructure.PULLBACK,
        regime=RegimeType.TRENDING_UP,
        swings=[],
        structure_events=[],
        liquidity_levels=[],
        liquidity_events=[],
        breakout_events=[],
        last_bos=None,
        last_choch=None,
        breakout_state=BreakoutState.NONE,
        freshness=Freshness.HISTORICAL,
        data_quality=DataQuality.VALID,
    )
    direction, _ = direction_from_state(mtf, snapshot)
    first = structure_evidence(direction, mtf, snapshot)
    second = structure_evidence(direction, mtf, snapshot)
    assert direction is SetupDirection.BULLISH
    assert first == second
    assert first.score is not None and first.score >= 60
