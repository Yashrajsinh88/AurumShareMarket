from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from app.ai.schemas import (
    AIAnswerSection,
    AIChatResponse,
    AIClaimType,
    AIGenerationMode,
    AIIntent,
    AIProviderStatus,
    AISectionKey,
    AIToolCall,
    AIToolResult,
)
from app.ai.version import AI_COMMAND_CENTER_VERSION
from app.engines.gold.schemas import EvidenceQuality


def _readable(value: object) -> str:
    return str(value).replace("_", " ").lower()


def _unique(items: list[str]) -> list[str]:
    return list(dict.fromkeys(item for item in items if item))


def _result(results: list[AIToolResult], name: str) -> AIToolResult | None:
    return next((item for item in results if item.name == name and item.succeeded), None)


def _citation_ids(result: AIToolResult | None) -> list[str]:
    return [item.id for item in result.citations] if result else []


def _section(
    key: AISectionKey,
    claim_type: AIClaimType,
    summary: str,
    result: AIToolResult | None,
    bullets: list[str] | None = None,
) -> AIAnswerSection:
    return AIAnswerSection(
        key=key,
        title=key.value.replace("_", " "),
        claim_type=claim_type,
        summary=summary,
        bullets=_unique(bullets or []),
        citation_ids=_citation_ids(result),
    )


def _structure_sections(result: AIToolResult) -> list[AIAnswerSection]:
    output = result.output
    summary = str(output.get("summary") or "Confirmed structure is unavailable.")
    bullets = [
        f"Higher timeframe: {output.get('higher_timeframe', 'UNKNOWN')}",
        f"Intraday: {output.get('intraday', 'UNKNOWN')}",
        f"Alignment: {output.get('alignment', 'UNKNOWN')}",
        f"15-minute regime: {output.get('regime', 'UNKNOWN')}",
    ]
    return [_section(AISectionKey.STRUCTURE, AIClaimType.FACT, summary, result, bullets)]


def _liquidity_sections(result: AIToolResult) -> list[AIAnswerSection]:
    levels = list(result.output.get("levels") or [])
    events = list(result.output.get("recent_events") or [])
    bullets = [
        f"{item.get('source_type', 'LEVEL')}: {item.get('reference_price')} "
        f"({item.get('status', 'UNKNOWN')}, strength {item.get('strength', '—')}/100)"
        for item in levels[:5]
        if isinstance(item, dict)
    ]
    if events and isinstance(events[-1], dict):
        latest = events[-1]
        bullets.append(
            f"Latest event: {_readable(latest.get('event_type', 'UNKNOWN'))} at "
            f"{latest.get('level')}"
        )
    summary = (
        f"{len(levels)} confirmed structural-liquidity levels and {len(events)} recent events "
        "were retrieved."
        if levels or events
        else "No confirmed structural-liquidity level was returned for this scope."
    )
    return [_section(AISectionKey.LIQUIDITY, AIClaimType.FACT, summary, result, bullets)]


def _breakout_sections(result: AIToolResult) -> list[AIAnswerSection]:
    events = list(result.output.get("events") or [])
    bullets: list[str] = []
    for item in events[-3:]:
        if isinstance(item, dict):
            bullets.append(
                f"{_readable(item.get('state', 'UNKNOWN'))} near {item.get('level')} — "
                f"Breakout Quality {item.get('quality', '—')}/100"
            )
    return [
        _section(
            AISectionKey.WHAT_HAPPENED,
            AIClaimType.FACT,
            f"Current breakout state is {_readable(result.output.get('state', 'UNKNOWN'))}.",
            result,
            bullets,
        )
    ]


def _gold_sections(result: AIToolResult) -> tuple[list[AIAnswerSection], dict[str, Any]]:
    output = result.output
    analysis = output.get("deterministic_analysis")
    analysis = analysis if isinstance(analysis, dict) else {}
    sections = [
        _section(
            AISectionKey.CURRENT_STATE,
            AIClaimType.FACT,
            str(analysis.get("summary") or "Gold state is unavailable."),
            result,
            [
                f"Price: {output.get('price', 'UNAVAILABLE')}",
                f"Higher timeframe: {output.get('higher_timeframe', 'UNKNOWN')}",
                f"Intraday: {output.get('intraday', 'UNKNOWN')}",
                f"Regime: {output.get('regime', 'UNKNOWN')}",
            ],
        )
    ]
    macro = output.get("macro")
    macro = macro if isinstance(macro, dict) else {}
    sections.append(
        _section(
            AISectionKey.MACRO_CONTEXT,
            AIClaimType.UNKNOWN if macro.get("availability") == "UNAVAILABLE" else AIClaimType.FACT,
            (
                "Gold macro direction is unavailable and was not inferred."
                if macro.get("availability") == "UNAVAILABLE"
                else f"Gold macro state is {_readable(macro.get('state', 'UNKNOWN'))}."
            ),
            result,
        )
    )
    return sections, analysis


def _why_sections(result: AIToolResult) -> list[AIAnswerSection]:
    output = result.output
    price = output.get("price_move")
    price = price if isinstance(price, dict) else {}
    primary = output.get("primary_driver")
    supporting = list(output.get("supporting_drivers") or [])
    technical = list(output.get("technical_amplifiers") or [])
    bullets = [
        f"Move: {price.get('percent_change', 'UNAVAILABLE')}% {price.get('direction', '')}",
        f"Window: {output.get('window', 'UNKNOWN')}",
        f"Evidence completeness: {output.get('evidence_completeness', 0)}%",
    ]
    sections = [
        _section(
            AISectionKey.WHAT_HAPPENED,
            AIClaimType.FACT,
            str(output.get("summary") or "The requested move could not be measured."),
            result,
            bullets,
        )
    ]
    if isinstance(primary, dict):
        why_summary = (
            f"{primary.get('claim_language', 'Evidence is consistent with')} "
            f"{primary.get('title', 'the highest-ranked available evidence')}."
        )
        why_bullets = [str(primary.get("detail") or "")]
        claim = AIClaimType.INFERENCE
    else:
        why_summary = (
            "No evidence-backed primary driver can be identified from the available feeds."
        )
        why_bullets = [
            f"{len(supporting)} supporting contributor(s)",
            f"{len(technical)} technical amplifier(s)",
        ]
        claim = AIClaimType.UNKNOWN
    sections.append(_section(AISectionKey.WHY, claim, why_summary, result, why_bullets))
    return sections


def _breadth_sections(result: AIToolResult) -> list[AIAnswerSection]:
    output = result.output
    return [
        _section(
            AISectionKey.CURRENT_STATE,
            AIClaimType.FACT,
            f"Observed India breadth is {_readable(output.get('label', 'UNKNOWN'))} at "
            f"{output.get('coverage_percent', 0)}% coverage.",
            result,
            [
                f"Advancers: {output.get('advancers', 'UNAVAILABLE')}",
                f"Decliners: {output.get('decliners', 'UNAVAILABLE')}",
                f"Advance/decline ratio: {output.get('advance_decline_ratio', 'UNAVAILABLE')}",
                "Coverage refers to the configured demo universe, not the full NIFTY 50.",
            ],
        )
    ]


def _sector_sections(result: AIToolResult) -> list[AIAnswerSection]:
    output = result.output
    rankings = list(output.get("rankings") or [])
    bullets = [
        f"#{item.get('rank')} {item.get('sector')}: {item.get('score')}/100"
        for item in rankings[:5]
        if isinstance(item, dict)
    ]
    return [
        _section(
            AISectionKey.MACRO_CONTEXT,
            AIClaimType.FACT,
            f"Strongest observed sector is {output.get('strongest') or 'UNAVAILABLE'}; "
            f"weakest is {output.get('weakest') or 'UNAVAILABLE'}.",
            result,
            bullets,
        )
    ]


def _relative_sections(result: AIToolResult) -> list[AIAnswerSection]:
    output = result.output
    return [
        _section(
            AISectionKey.MACRO_CONTEXT,
            AIClaimType.FACT,
            f"{output.get('symbol')} relative strength versus the market is "
            f"{_readable(output.get('versus_market', 'UNKNOWN'))}.",
            result,
            [
                f"Relative-strength score: {output.get('score', 'UNAVAILABLE')}",
                f"Market-relative 5-day return: {output.get('market_relative_5d', 'UNAVAILABLE')}",
                f"Sector-relative state: {output.get('versus_sector', 'UNAVAILABLE')}",
            ],
        )
    ]


def _news_sections(result: AIToolResult) -> list[AIAnswerSection]:
    output = result.output
    articles = list(output.get("articles") or [])
    bullets = [
        f"{item.get('source')}: {item.get('title')} ({item.get('materiality')})"
        for item in articles[:5]
        if isinstance(item, dict)
    ]
    return [
        _section(
            AISectionKey.NEWS,
            AIClaimType.FACT if articles else AIClaimType.UNKNOWN,
            (
                f"{len(articles)} normalized, time-bounded news item(s) were retrieved."
                if articles
                else str(output.get("reason") or "No authorized news item is available.")
            ),
            result,
            bullets,
        )
    ]


def _setup_sections(
    result: AIToolResult, *, discovery: bool
) -> tuple[list[AIAnswerSection], dict[str, Any] | None]:
    if discovery:
        candidates = list(result.output.get("candidates") or [])
        candidate = candidates[0] if candidates and isinstance(candidates[0], dict) else None
        bullets = [
            f"#{item.get('rank')} {item.get('symbol')} — {item.get('status')} — "
            f"quality {item.get('setup_quality')}/100 — completeness "
            f"{item.get('evidence_completeness')}%"
            for item in candidates[:5]
            if isinstance(item, dict)
        ]
        summary = (
            f"The highest-ranked current assessment is {candidate.get('symbol')} at "
            f"{candidate.get('setup_quality')}/100 Setup Quality."
            if candidate
            else "No setup assessment is currently available."
        )
    else:
        candidate = result.output
        bullets = [str(item) for item in candidate.get("why", [])]
        summary = (
            f"{candidate.get('symbol')} is {candidate.get('status')} for a "
            f"{_readable(candidate.get('setup_type', 'UNKNOWN'))} assessment with "
            f"Setup Quality {candidate.get('setup_quality')}/100 and evidence completeness "
            f"{candidate.get('evidence_completeness')}%."
        )
    sections = [
        _section(
            AISectionKey.CURRENT_STATE,
            AIClaimType.FACT,
            summary,
            result,
            bullets,
        )
    ]
    if candidate:
        sections.append(
            _section(
                AISectionKey.WHAT_TO_WATCH,
                AIClaimType.SCENARIO,
                "Confirmation and invalidation remain conditional; this is not a trade order.",
                result,
                [
                    *[f"Confirm: {item}" for item in candidate.get("confirmation", [])[:3]],
                    *[f"Invalidate: {item}" for item in candidate.get("invalidation", [])[:3]],
                ],
            )
        )
    return sections, candidate


def _health_section(result: AIToolResult) -> AIAnswerSection:
    sources = list(result.output.get("sources") or [])
    unavailable = [
        item
        for item in sources
        if isinstance(item, dict) and item.get("status") in {"UNAVAILABLE", "STALE"}
    ]
    bullets = [
        f"{item.get('provider')} / {item.get('capability')}: {item.get('status')}"
        for item in sources[:8]
        if isinstance(item, dict)
    ]
    verb = "is" if len(unavailable) == 1 else "are"
    return _section(
        AISectionKey.DATA_QUALITY,
        AIClaimType.FACT,
        f"{len(sources)} source-capability record(s) were checked; "
        f"{len(unavailable)} {verb} unavailable or stale.",
        result,
        bullets,
    )


def compose_deterministic(
    *,
    analysis_id: str,
    question: str,
    intent: AIIntent,
    scope: str,
    instrument: str | None,
    results: list[AIToolResult],
    provider_status: AIProviderStatus,
    provider: str | None,
    model: str | None,
) -> AIChatResponse:
    sections: list[AIAnswerSection] = []
    market_state = "UNKNOWN"
    action = "WAIT"
    bull_case: str | None = None
    bear_case: str | None = None
    range_case: str | None = None
    confirmation: list[str] = []
    invalidation: list[str] = []
    risks: list[str] = []
    what_to_watch: list[str] = []

    structure = _result(results, "get_market_structure")
    liquidity = _result(results, "get_liquidity_map")
    breakout = _result(results, "get_breakout_state")
    gold = _result(results, "get_gold_state")
    why = _result(results, "get_why_moved_evidence")
    breadth = _result(results, "get_market_breadth")
    sectors = _result(results, "get_sector_strength")
    relative = _result(results, "get_relative_strength")
    news = _result(results, "get_recent_news")
    setup_feed = _result(results, "get_setup_candidates")
    setup = _result(results, "get_setup_candidate")
    health = _result(results, "get_data_health")

    if gold:
        gold_sections, analysis = _gold_sections(gold)
        sections.extend(gold_sections)
        market_state = str(analysis.get("market_state") or gold.output.get("higher_timeframe"))
        action = str(analysis.get("action") or "WAIT")
        bull_case = str(analysis.get("bull_case") or "") or None
        bear_case = str(analysis.get("bear_case") or "") or None
        range_case = str(analysis.get("range_case") or "") or None
        confirmation = [str(item) for item in analysis.get("confirmation", [])]
        invalidation = [str(item) for item in analysis.get("invalidation", [])]
        risks = [str(item) for item in analysis.get("risks", [])]
    if structure:
        sections.extend(_structure_sections(structure))
        market_state = str(structure.output.get("higher_timeframe") or market_state)
    if liquidity:
        sections.extend(_liquidity_sections(liquidity))
    if breakout:
        sections.extend(_breakout_sections(breakout))
    if why:
        sections.extend(_why_sections(why))
        market_state = str(why.output.get("price_move", {}).get("direction", market_state))
    if breadth:
        sections.extend(_breadth_sections(breadth))
        if not structure and not gold:
            market_state = str(breadth.output.get("label") or market_state)
    if sectors:
        sections.extend(_sector_sections(sectors))
    if relative:
        sections.extend(_relative_sections(relative))
    if news:
        sections.extend(_news_sections(news))

    setup_candidate: dict[str, Any] | None = None
    if setup:
        setup_sections, setup_candidate = _setup_sections(setup, discovery=False)
        sections.extend(setup_sections)
    elif setup_feed:
        setup_sections, setup_candidate = _setup_sections(setup_feed, discovery=True)
        sections.extend(setup_sections)
    if setup_candidate:
        market_state = str(setup_candidate.get("direction") or market_state)
        action = str(setup_candidate.get("action_label") or setup_candidate.get("status") or action)
        confirmation = [str(item) for item in setup_candidate.get("confirmation", [])]
        invalidation = [str(item) for item in setup_candidate.get("invalidation", [])]
        risks.extend(str(item) for item in setup_candidate.get("risks", []))
        what_to_watch = confirmation[:3] + invalidation[:3]

    if health:
        sections.append(_health_section(health))

    citations = []
    for result in results:
        citations.extend(result.citations)
    citations = list({item.id: item for item in citations}.values())
    limitations = _unique(
        [item for result in results for item in result.limitations]
        + [
            result.error or f"{result.name} was unavailable."
            for result in results
            if not result.succeeded
        ]
    )
    if provider_status is not AIProviderStatus.AVAILABLE:
        limitations.append(
            "No authorized AI analysis provider is available; this response is an audited "
            "deterministic synthesis of tool outputs."
        )

    successful = [item for item in results if item.succeeded]
    if why:
        evidence_quality = EvidenceQuality(str(why.output.get("evidence_quality", "LOW")))
    elif not successful:
        evidence_quality = EvidenceQuality.INSUFFICIENT
    elif any(item.limitations for item in successful):
        evidence_quality = EvidenceQuality.LOW
    else:
        evidence_quality = EvidenceQuality.MEDIUM

    primary_section = next(
        (item for item in sections if item.key is not AISectionKey.DATA_QUALITY),
        None,
    )
    summary = (
        primary_section.summary
        if primary_section
        else "Required market tools returned no usable evidence; no market conclusion was produced."
    )
    market_results = [
        item for item in successful if item.name not in {"get_data_health", "get_recent_news"}
    ]
    as_of = max(
        (item.observed_at for item in market_results or successful),
        default=datetime.now(UTC),
    )
    return AIChatResponse(
        analysis_id=analysis_id,
        question=question,
        intent=intent,
        scope=scope,
        instrument=instrument,
        as_of=as_of,
        engine_version=AI_COMMAND_CENTER_VERSION,
        generation_mode=AIGenerationMode.DETERMINISTIC,
        provider_status=provider_status,
        provider=provider,
        model=model,
        market_state=market_state,
        action=action,
        evidence_quality=evidence_quality,
        summary=summary,
        sections=sections,
        bull_case=bull_case,
        bear_case=bear_case,
        range_case=range_case,
        confirmation=_unique(confirmation),
        invalidation=_unique(invalidation),
        risks=_unique(risks),
        what_to_watch=_unique(what_to_watch),
        data_limitations=_unique(limitations),
        citations=citations,
        tool_calls=[
            AIToolCall(
                name=item.name,
                arguments=item.arguments,
                succeeded=item.succeeded,
                observed_at=item.observed_at,
                error=item.error,
            )
            for item in results
        ],
        disclaimer=(
            "This is evidence-bounded market analysis, not a guarantee, trade instruction, or "
            "proof of causality. Deterministic engines—not the language layer—calculate market "
            "facts."
        ),
    )
