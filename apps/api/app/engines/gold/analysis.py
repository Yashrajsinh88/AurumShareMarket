from __future__ import annotations

from app.engines.gold.schemas import (
    AIStatus,
    AnalysisAction,
    AnalysisSection,
    Availability,
    EventModeStatus,
    EvidenceQuality,
    GenerationMode,
    GoldAnalysis,
    GoldMarketState,
)


def _readable(value: str) -> str:
    return value.replace("_", " ").lower()


def _structure_section(state: GoldMarketState) -> AnalysisSection:
    if state.structure is None or state.spot_state is None:
        return AnalysisSection(
            bias="UNKNOWN",
            explanation="Confirmed Gold structure is unavailable.",
            unknowns=["Multi-timeframe structure could not be established."],
        )
    facts = [
        f"Higher-timeframe structure is {_readable(state.structure.higher_timeframe)}.",
        f"Intraday structure is {_readable(state.structure.intraday)}.",
        f"The 15-minute regime is {_readable(state.spot_state.regime.value)}.",
    ]
    return AnalysisSection(
        bias=state.structure.higher_timeframe,
        explanation=state.structure.summary,
        facts=facts,
    )


def _liquidity_section(state: GoldMarketState) -> AnalysisSection:
    context = state.structural_liquidity
    facts: list[str] = []
    if context.nearest_above is not None:
        facts.append(
            f"Nearest confirmed liquidity above is {context.nearest_above.source_type.value} "
            f"at {context.nearest_above.reference_price}."
        )
    if context.nearest_below is not None:
        facts.append(
            f"Nearest confirmed liquidity below is {context.nearest_below.source_type.value} "
            f"at {context.nearest_below.reference_price}."
        )
    if context.recent_sweep is not None:
        facts.append(
            f"The latest confirmed liquidity event is "
            f"{_readable(context.recent_sweep.event_type.value)}."
        )
    unknowns = []
    if state.comex_exchange_liquidity.availability is Availability.UNAVAILABLE:
        unknowns.append("Licensed COMEX exchange-liquidity data is unavailable.")
    return AnalysisSection(
        bias="TWO_SIDED" if context.nearest_above and context.nearest_below else "UNKNOWN",
        explanation=(
            "Confirmed structural levels describe observed price behavior; they do not prove "
            "that resting orders remain at those prices."
        ),
        facts=facts,
        unknowns=unknowns,
    )


def _macro_section(state: GoldMarketState) -> AnalysisSection:
    available = [item for item in state.macro.components if item.available]
    if not available:
        return AnalysisSection(
            bias="UNKNOWN",
            explanation=(
                "Gold macro direction is not inferred because no current macro series is available."
            ),
            unknowns=[
                item.reason or f"{item.label} is unavailable." for item in state.macro.components
            ],
        )
    facts = [
        f"{item.label}: {item.value} {item.unit or ''} ({item.freshness.value}, {item.source})."
        for item in available
    ]
    return AnalysisSection(
        bias=state.macro.state,
        explanation="Macro state uses only normalized observations with explicit frequencies.",
        facts=facts,
    )


def _evidence_quality(state: GoldMarketState) -> EvidenceQuality:
    if not state.available or state.structure is None:
        return EvidenceQuality.INSUFFICIENT
    sessions_available = any(item.candle_count for item in state.sessions.sessions)
    if state.macro.availability is Availability.AVAILABLE and sessions_available:
        return EvidenceQuality.HIGH
    if sessions_available:
        return EvidenceQuality.MEDIUM
    return EvidenceQuality.LOW


def build_gold_analysis(state: GoldMarketState) -> GoldAnalysis:
    structure = _structure_section(state)
    liquidity = _liquidity_section(state)
    macro = _macro_section(state)
    higher = state.structure.higher_timeframe if state.structure else "UNKNOWN"
    intraday = state.structure.intraday if state.structure else "UNKNOWN"
    bullish = higher == "BULLISH"
    bearish = higher == "BEARISH"
    event_active = state.event_mode.status is EventModeStatus.ACTIVE
    if not state.available:
        action = AnalysisAction.NO_SETUP
    elif event_active:
        action = AnalysisAction.WAIT
    elif bullish or bearish:
        action = AnalysisAction.SETUP_FORMING
    else:
        action = AnalysisAction.NO_SETUP

    summary = (
        f"Gold higher-timeframe structure is {_readable(higher)}, while intraday structure is "
        f"{_readable(intraday)}."
        if state.structure
        else "Gold structure is unavailable; no directional conclusion is produced."
    )
    bull_case = (
        "Bullish continuation remains a scenario if price accepts above confirmed overhead "
        "structural liquidity with follow-through."
    )
    bear_case = (
        "A bearish scenario strengthens only if price closes through confirmed downside "
        "structure and remains accepted below it."
    )
    range_case = (
        "If neither boundary is accepted, two-sided rotation between confirmed liquidity "
        "levels remains the range scenario."
    )
    confirmation: list[str] = []
    invalidation: list[str] = []
    if state.structural_liquidity.nearest_above is not None:
        confirmation.append(
            "Close acceptance above "
            f"{state.structural_liquidity.nearest_above.source_type.value} "
            f"at {state.structural_liquidity.nearest_above.reference_price}."
        )
    if state.structural_liquidity.nearest_below is not None:
        invalidation.append(
            "Close acceptance below "
            f"{state.structural_liquidity.nearest_below.source_type.value} "
            f"at {state.structural_liquidity.nearest_below.reference_price}."
        )
    counter_evidence = [
        f"Intraday structure is {_readable(intraday)}, which may conflict with the "
        "higher timeframe."
    ]
    if state.macro.availability is not Availability.AVAILABLE:
        counter_evidence.append("Macro confirmation is unavailable and cannot support the view.")
    if event_active:
        counter_evidence.append("A high-impact event is close; breakout reliability is reduced.")
    risks = [
        "Structural liquidity is inferred from confirmed price behavior, not observed "
        "global orders.",
        "Historical demo replay is not a live market feed."
        if state.freshness.value == "HISTORICAL"
        else "Provider freshness can change before the next update.",
    ]
    return GoldAnalysis(
        as_of=state.as_of,
        engine_version=state.engine_version,
        generation_mode=GenerationMode.DETERMINISTIC,
        ai_status=AIStatus.UNAVAILABLE,
        market_state=f"{higher}_{intraday}",
        summary=summary,
        evidence_quality=_evidence_quality(state),
        structure=structure,
        liquidity=liquidity,
        macro=macro,
        event_risk="HIGH"
        if event_active
        else "UNKNOWN"
        if state.economic_events.availability is Availability.UNAVAILABLE
        else "LOW",
        action=action,
        bull_case=bull_case,
        bear_case=bear_case,
        range_case=range_case,
        confirmation=confirmation,
        invalidation=invalidation,
        counter_evidence=counter_evidence,
        risks=risks,
        data_limitations=state.limitations,
    )
