from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import structlog
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.ai.composer import compose_deterministic
from app.ai.provider import AIAnalysisProvider
from app.ai.schemas import (
    AIAnalyzeRequest,
    AICapabilities,
    AIChatRequest,
    AIChatResponse,
    AIGenerationMode,
    AIHistory,
    AIHistoryItem,
    AIIntent,
    AIProviderStatus,
    AIProviderSynthesis,
    AISectionKey,
)
from app.ai.tools import AI_TOOL_NAMES, AIMarketToolRegistry
from app.ai.version import AI_COMMAND_CENTER_VERSION, AI_PROMPT_VERSION
from app.models.gold import AIAnalysisRecord, AIToolCallRecord
from app.models.user import User

logger = structlog.get_logger(__name__)

SUGGESTED_QUESTIONS = [
    "Gold abhi kaisa hai?",
    "Gold aaj kyun up hai?",
    "Kya current Gold breakout genuine hai?",
    "Gold ki nearest liquidity kaha hai?",
    "NIFTY market breadth kaisi hai?",
    "Aaj India me strongest sector konsa hai?",
    "Best setup kya hai?",
    "RELIANCE ka current structure explain karo.",
]


def _unique(items: list[str]) -> list[str]:
    return list(dict.fromkeys(item for item in items if item))


class AICommandCenterService:
    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        tools: AIMarketToolRegistry,
        provider: AIAnalysisProvider,
    ) -> None:
        self._session_factory = session_factory
        self._tools = tools
        self._provider = provider

    async def initialize(self) -> None:
        await self._tools.initialize()
        await logger.ainfo(
            "ai_command_center_initialized",
            engine_version=AI_COMMAND_CENTER_VERSION,
            provider=self._provider.descriptor.name,
            provider_available=self._provider.descriptor.available,
            tools=len(AI_TOOL_NAMES),
        )

    def capabilities(self) -> AICapabilities:
        descriptor = self._provider.descriptor
        return AICapabilities(
            as_of=datetime.now(UTC),
            engine_version=AI_COMMAND_CENTER_VERSION,
            provider_status=(
                AIProviderStatus.AVAILABLE if descriptor.available else AIProviderStatus.UNAVAILABLE
            ),
            provider=descriptor.name,
            model=descriptor.model,
            generation_mode=(
                AIGenerationMode.AI_PROVIDER
                if descriptor.available
                else AIGenerationMode.DETERMINISTIC
            ),
            tools=AI_TOOL_NAMES,
            suggested_questions=SUGGESTED_QUESTIONS,
            limitations=(
                []
                if descriptor.available
                else [descriptor.reason or "No authorized AI provider is configured."]
            ),
        )

    async def analyze(self, request: AIAnalyzeRequest, user: User) -> AIChatResponse:
        questions = {
            AIIntent.MARKET_SUMMARY: f"Explain the current market state for {request.symbol}.",
            AIIntent.WHY_MOVED: f"Why did {request.symbol} move?",
            AIIntent.STRUCTURE: f"Explain the current structure for {request.symbol}.",
            AIIntent.LIQUIDITY: f"Where is the nearest liquidity for {request.symbol}?",
            AIIntent.BREAKOUT: f"Explain the current breakout state for {request.symbol}.",
            AIIntent.SETUP_EXPLANATION: f"Explain the current setup for {request.symbol}.",
        }
        question = questions.get(
            request.focus,
            f"Provide a {request.focus.value.lower()} analysis for {request.symbol}.",
        )
        return await self.chat(AIChatRequest(question=question, symbol=request.symbol), user)

    async def chat(self, request: AIChatRequest, user: User) -> AIChatResponse:
        requested_as_of = request.as_of
        if requested_as_of and (
            requested_as_of.tzinfo is None or requested_as_of.utcoffset() is None
        ):
            requested_as_of = requested_as_of.replace(tzinfo=UTC)
        if requested_as_of and requested_as_of > datetime.now(UTC) + timedelta(minutes=1):
            raise ValueError("as_of cannot be in the future")
        intent, symbol, scope = self._route(request.question, request.symbol)
        planned_tools = self._plan(intent, symbol, scope)
        analysis_id = uuid4()
        descriptor = self._provider.descriptor
        provider_status = (
            AIProviderStatus.AVAILABLE if descriptor.available else AIProviderStatus.UNAVAILABLE
        )
        await self._start_record(
            analysis_id=analysis_id,
            user=user,
            question=request.question,
            intent=intent,
            scope=scope,
            symbol=symbol,
            provider_status=provider_status,
        )
        results = list(
            await asyncio.gather(
                *[
                    self._tools.call(name, symbol=symbol, as_of=requested_as_of)
                    for name in planned_tools
                ]
            )
        )
        draft = compose_deterministic(
            analysis_id=str(analysis_id),
            question=request.question,
            intent=intent,
            scope=scope,
            instrument=symbol,
            results=results,
            provider_status=provider_status,
            provider=descriptor.name,
            model=descriptor.model,
        )
        response = draft
        provider_error: str | None = None
        if descriptor.available:
            try:
                synthesis = await self._provider.synthesize(
                    question=request.question,
                    draft=draft,
                    evidence=results,
                )
                self._validate_synthesis(synthesis, draft)
                response = draft.model_copy(
                    update={
                        **synthesis.model_dump(),
                        "generation_mode": AIGenerationMode.AI_PROVIDER,
                        "provider_status": AIProviderStatus.AVAILABLE,
                        "data_limitations": _unique(
                            draft.data_limitations + synthesis.data_limitations
                        ),
                    }
                )
            except Exception as exc:
                provider_error = f"AI provider synthesis failed: {type(exc).__name__}"
                await logger.awarning(
                    "ai_provider_synthesis_failed",
                    analysis_id=str(analysis_id),
                    error_type=type(exc).__name__,
                )
                response = draft.model_copy(
                    update={
                        "provider_status": AIProviderStatus.ERROR,
                        "data_limitations": _unique(
                            [
                                *draft.data_limitations,
                                "The configured AI provider failed validation or delivery; the "
                                "audited deterministic synthesis was returned instead.",
                            ]
                        ),
                    }
                )
        await self._complete_record(
            analysis_id=analysis_id,
            response=response,
            results=[item.model_dump(mode="json") for item in results],
            provider_error=provider_error,
        )
        return response

    async def history(self, user: User, limit: int) -> AIHistory:
        async with self._session_factory() as session:
            records = list(
                (
                    await session.scalars(
                        select(AIAnalysisRecord)
                        .where(AIAnalysisRecord.user_id == user.id)
                        .order_by(desc(AIAnalysisRecord.requested_at))
                        .limit(limit)
                    )
                ).all()
            )
        return AIHistory(
            as_of=datetime.now(UTC),
            items=[
                AIHistoryItem(
                    analysis_id=str(item.id),
                    requested_at=item.requested_at,
                    completed_at=item.completed_at,
                    question=item.question,
                    intent=AIIntent(item.intent),
                    instrument=self._instrument_from_result(item.result),
                    status=item.status,
                    generation_mode=AIGenerationMode(item.generation_mode),
                    provider_status=AIProviderStatus(item.provider_status),
                    summary=(
                        str(item.result.get("summary")) if item.result.get("summary") else None
                    ),
                )
                for item in records
            ],
        )

    def _route(
        self, question: str, requested_symbol: str | None
    ) -> tuple[AIIntent, str | None, str]:
        lowered = question.casefold()
        symbol = requested_symbol
        if symbol and symbol not in self._tools.symbols:
            raise KeyError(symbol)
        if not symbol:
            aliases = [
                ("bank nifty", "BANKNIFTY"),
                ("banknifty", "BANKNIFTY"),
                ("gold", "XAUUSD"),
                ("xauusd", "XAUUSD"),
                ("nifty", "NIFTY"),
            ]
            symbol = next((value for label, value in aliases if label in lowered), None)
            if symbol is None:
                symbol = next(
                    (
                        candidate
                        for candidate in sorted(self._tools.symbols, key=len, reverse=True)
                        if candidate.casefold() in lowered
                    ),
                    None,
                )

        if any(word in lowered for word in ("why", "kyun", "kyu", "reason for", "moved")):
            intent = AIIntent.WHY_MOVED
        elif "liquidity" in lowered:
            intent = AIIntent.LIQUIDITY
        elif any(word in lowered for word in ("breakout", "breakdown", "genuine")):
            intent = AIIntent.BREAKOUT
        elif "structure" in lowered:
            intent = AIIntent.STRUCTURE
        elif "breadth" in lowered:
            intent = AIIntent.MARKET_BREADTH
        elif "sector" in lowered:
            intent = AIIntent.SECTOR_STRENGTH
        elif "setup" in lowered and symbol:
            intent = AIIntent.SETUP_EXPLANATION
        elif "setup" in lowered:
            intent = AIIntent.SETUP_DISCOVERY
        elif any(word in lowered for word in ("data health", "feed health", "source health")):
            intent = AIIntent.DATA_HEALTH
        else:
            intent = AIIntent.MARKET_SUMMARY

        if (
            intent
            in {
                AIIntent.WHY_MOVED,
                AIIntent.STRUCTURE,
                AIIntent.LIQUIDITY,
                AIIntent.BREAKOUT,
                AIIntent.SETUP_EXPLANATION,
            }
            and not symbol
        ):
            raise ValueError("Please specify an instrument for this question.")
        scope = (
            "GOLD"
            if symbol == "XAUUSD"
            else "INDIA"
            if symbol or intent in {AIIntent.MARKET_BREADTH, AIIntent.SECTOR_STRENGTH}
            else "MARKET"
        )
        return intent, symbol, scope

    @staticmethod
    def _plan(intent: AIIntent, symbol: str | None, scope: str) -> list[str]:
        plans = {
            AIIntent.WHY_MOVED: ["get_why_moved_evidence", "get_data_health"],
            AIIntent.STRUCTURE: ["get_market_structure", "get_data_health"],
            AIIntent.LIQUIDITY: [
                "get_market_structure",
                "get_liquidity_map",
                "get_data_health",
            ],
            AIIntent.BREAKOUT: [
                "get_market_structure",
                "get_breakout_state",
                "get_data_health",
            ],
            AIIntent.MARKET_BREADTH: [
                "get_market_breadth",
                "get_sector_strength",
                "get_data_health",
            ],
            AIIntent.SECTOR_STRENGTH: [
                "get_sector_strength",
                "get_market_breadth",
                "get_data_health",
            ],
            AIIntent.SETUP_DISCOVERY: ["get_setup_candidates", "get_data_health"],
            AIIntent.SETUP_EXPLANATION: [
                "get_setup_candidate",
                "get_market_structure",
                "get_data_health",
            ],
            AIIntent.DATA_HEALTH: ["get_data_health"],
        }
        if intent in plans:
            return plans[intent]
        if symbol == "XAUUSD":
            return [
                "get_gold_state",
                "get_market_structure",
                "get_recent_news",
                "get_data_health",
            ]
        if symbol:
            return [
                "get_market_structure",
                "get_relative_strength",
                "get_setup_candidate",
                "get_recent_news",
                "get_data_health",
            ]
        if scope == "MARKET":
            return [
                "get_gold_state",
                "get_market_breadth",
                "get_sector_strength",
                "get_setup_candidates",
                "get_data_health",
            ]
        return ["get_data_health"]

    @staticmethod
    def _validate_synthesis(synthesis: AIProviderSynthesis, draft: AIChatResponse) -> None:
        if (
            synthesis.market_state != draft.market_state
            or synthesis.action != draft.action
            or synthesis.evidence_quality is not draft.evidence_quality
        ):
            raise ValueError("provider contradicted deterministic market state")
        citation_ids = {item.id for item in draft.citations}
        for section in synthesis.sections:
            if not set(section.citation_ids).issubset(citation_ids):
                raise ValueError("provider returned an unknown citation")
            if section.claim_type.value == "FACT" and not section.citation_ids:
                raise ValueError("provider returned an uncited fact")
        required = {item.key for item in draft.sections if item.key is AISectionKey.DATA_QUALITY}
        if required and not required.intersection(item.key for item in synthesis.sections):
            raise ValueError("provider omitted the data-quality section")

    async def _start_record(
        self,
        *,
        analysis_id: UUID,
        user: User,
        question: str,
        intent: AIIntent,
        scope: str,
        symbol: str | None,
        provider_status: AIProviderStatus,
    ) -> None:
        descriptor = self._provider.descriptor
        async with self._session_factory() as session:
            session.add(
                AIAnalysisRecord(
                    id=analysis_id,
                    instrument_id=self._tools.instrument_id(symbol),
                    user_id=user.id,
                    requested_at=datetime.now(UTC),
                    question=question,
                    intent=intent.value,
                    scope=scope,
                    status="IN_PROGRESS",
                    generation_mode=AIGenerationMode.DETERMINISTIC.value,
                    provider_status=provider_status.value,
                    model=descriptor.model,
                    prompt_version=AI_PROMPT_VERSION,
                    data_freshness={},
                    evidence_snapshot={},
                    result={},
                )
            )
            await session.commit()

    async def _complete_record(
        self,
        *,
        analysis_id: UUID,
        response: AIChatResponse,
        results: list[dict[str, Any]],
        provider_error: str | None,
    ) -> None:
        async with self._session_factory() as session:
            record = await session.get(AIAnalysisRecord, analysis_id)
            if record is None:
                raise RuntimeError("AI analysis audit record was not found")
            record.completed_at = datetime.now(UTC)
            record.status = "COMPLETED"
            record.generation_mode = response.generation_mode.value
            record.provider_status = response.provider_status.value
            record.data_freshness = {
                item.id: {
                    "as_of": item.as_of.isoformat(),
                    "freshness": item.freshness.value,
                    "quality": item.quality.value,
                }
                for item in response.citations
            }
            record.evidence_snapshot = {"tool_results": results}
            record.result = response.model_dump(mode="json")
            record.error = provider_error
            session.add_all(
                [
                    AIToolCallRecord(
                        analysis_id=analysis_id,
                        tool_name=str(item["name"]),
                        called_at=datetime.now(UTC),
                        succeeded=bool(item["succeeded"]),
                        tool_input=dict(item["arguments"]),
                        tool_output={
                            "output": item["output"],
                            "citations": item["citations"],
                            "limitations": item["limitations"],
                            "error": item["error"],
                        },
                    )
                    for item in results
                ]
            )
            await session.commit()

    @staticmethod
    def _instrument_from_result(result: dict[str, Any]) -> str | None:
        value = result.get("instrument")
        return str(value) if value else None
