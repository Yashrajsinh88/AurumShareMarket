from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.ai.provider import UnavailableAIProvider
from app.ai.schemas import AIChatRequest, AIGenerationMode, AIIntent, AIProviderStatus
from app.ai.tools import AIMarketToolRegistry
from app.engines.data_quality import DataQualityEngine
from app.engines.setups.profiles import build_profiles
from app.models.gold import AIAnalysisRecord, AIToolCallRecord
from app.models.user import User
from app.providers.demo import DemoMarketDataProvider
from app.providers.news import UnavailableNewsProvider
from app.services.ai import AICommandCenterService
from app.services.gold import GoldIntelligenceService
from app.services.india import IndiaIntelligenceService
from app.services.market_stream import MarketStreamService
from app.services.news import NewsIntelligenceService
from app.services.setups import SetupScannerService
from app.services.structure import StructureService
from app.services.why_moved import WhyMovedService
from app.websocket.hub import WebSocketHub


async def test_ai_command_center_tools_citations_and_audit_pipeline(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    structure = StructureService(session_factory)
    gold = GoldIntelligenceService(session_factory, structure)
    india = IndiaIntelligenceService(session_factory, structure)
    news = NewsIntelligenceService(session_factory, UnavailableNewsProvider())
    scanner = SetupScannerService(
        session_factory,
        structure,
        gold,
        india,
        news,
        build_profiles(
            gold_weights={
                "structure": 20,
                "liquidity": 15,
                "flow": 15,
                "macro": 15,
                "breakout_quality": 10,
                "session_context": 10,
                "news_events": 10,
                "location": 5,
            },
            india_weights={
                "structure": 20,
                "volume": 15,
                "liquidity": 10,
                "relative_strength": 15,
                "sector": 10,
                "market_breadth": 10,
                "news": 10,
                "location_risk": 10,
            },
            ready_threshold=80,
            forming_threshold=65,
            minimum_completeness=60,
            gold_horizon_minutes=360,
            india_horizon_minutes=1440,
        ),
    )
    market = MarketStreamService(
        provider=DemoMarketDataProvider(),
        session_factory=session_factory,
        redis=None,
        quality_engine=DataQualityEngine(0.2),
        hub=WebSocketHub(),
        max_candle_limit=1000,
        structure_service=structure,
        gold_service=gold,
        india_service=india,
        setup_scanner_service=scanner,
    )
    await market.initialize()
    await news.initialize()
    await scanner.initialize()
    why_moved = WhyMovedService(session_factory, structure, gold, india, news)
    await why_moved.initialize()
    tools = AIMarketToolRegistry(
        session_factory,
        structure,
        gold,
        india,
        news,
        scanner,
        why_moved,
    )
    service = AICommandCenterService(session_factory, tools, UnavailableAIProvider())
    await service.initialize()

    async with session_factory() as session:
        user = User(
            email="ai-audit@example.com",
            password_hash="not-used-by-this-service-test",
        )
        session.add(user)
        await session.commit()
        await session.refresh(user)

    gold_answer = await service.chat(AIChatRequest(question="Gold abhi kaisa hai?"), user)
    setup_answer = await service.chat(AIChatRequest(question="Best setup kya hai?"), user)
    structure_answer = await service.chat(
        AIChatRequest(question="RELIANCE ka current structure explain karo."), user
    )

    assert gold_answer.intent is AIIntent.MARKET_SUMMARY
    assert gold_answer.instrument == "XAUUSD"
    assert gold_answer.generation_mode is AIGenerationMode.DETERMINISTIC
    assert gold_answer.provider_status is AIProviderStatus.UNAVAILABLE
    assert gold_answer.tool_calls
    assert gold_answer.citations
    assert all(
        section.citation_ids
        for section in gold_answer.sections
        if section.claim_type.value == "FACT"
    )
    assert any("authorized AI analysis provider" in item for item in gold_answer.data_limitations)
    assert setup_answer.intent is AIIntent.SETUP_DISCOVERY
    assert any(item.name == "get_setup_candidates" for item in setup_answer.tool_calls)
    assert structure_answer.intent is AIIntent.STRUCTURE
    assert structure_answer.instrument == "RELIANCE"
    assert any(item.name == "get_market_structure" for item in structure_answer.tool_calls)

    history = await service.history(user, 10)
    assert len(history.items) == 3
    assert history.items[0].question == structure_answer.question

    async with session_factory() as session:
        analysis_count = await session.scalar(select(func.count()).select_from(AIAnalysisRecord))
        tool_count = await session.scalar(select(func.count()).select_from(AIToolCallRecord))
    assert analysis_count == 3
    assert tool_count == sum(
        len(item.tool_calls) for item in (gold_answer, setup_answer, structure_answer)
    )
