from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.ai.schemas import AICitation, AIToolResult
from app.engines.gold.schemas import Availability
from app.engines.why_moved.schemas import AttributionWindow
from app.models.health import DataSourceHealth
from app.models.instrument import Instrument
from app.schemas.common import DataQuality, Freshness, Timeframe
from app.services.gold import GoldIntelligenceService
from app.services.india import IndiaIntelligenceService
from app.services.news import NewsIntelligenceService
from app.services.setups import SetupScannerService
from app.services.structure import StructureService
from app.services.why_moved import WhyMovedService

AI_TOOL_NAMES = [
    "get_market_structure",
    "get_liquidity_map",
    "get_breakout_state",
    "get_gold_state",
    "get_market_breadth",
    "get_sector_strength",
    "get_relative_strength",
    "get_recent_news",
    "get_setup_candidates",
    "get_setup_candidate",
    "get_data_health",
    "get_why_moved_evidence",
]


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _citation(
    *,
    identifier: str,
    tool_name: str,
    label: str,
    source: str,
    reference: str,
    as_of: datetime,
    freshness: Freshness,
    quality: DataQuality,
) -> AICitation:
    return AICitation(
        id=identifier,
        tool_name=tool_name,
        label=label,
        source=source,
        source_reference=reference,
        as_of=_utc(as_of),
        freshness=freshness,
        quality=quality,
    )


class AIMarketToolRegistry:
    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        structure: StructureService,
        gold: GoldIntelligenceService,
        india: IndiaIntelligenceService,
        news: NewsIntelligenceService,
        setups: SetupScannerService,
        why_moved: WhyMovedService,
    ) -> None:
        self._session_factory = session_factory
        self._structure = structure
        self._gold = gold
        self._india = india
        self._news = news
        self._setups = setups
        self._why_moved = why_moved
        self._instruments: dict[str, UUID] = {}

    async def initialize(self) -> None:
        async with self._session_factory() as session:
            instruments = list((await session.scalars(select(Instrument))).all())
        self._instruments = {item.symbol: item.id for item in instruments}

    @property
    def symbols(self) -> set[str]:
        return set(self._instruments)

    def instrument_id(self, symbol: str | None) -> UUID | None:
        return self._instruments.get(symbol) if symbol else None

    async def call(
        self,
        name: str,
        *,
        symbol: str | None = None,
        as_of: datetime | None = None,
    ) -> AIToolResult:
        observed_at = _utc(as_of or datetime.now(UTC))
        arguments: dict[str, str | int | bool | None] = {
            "symbol": symbol,
            "as_of": observed_at.isoformat(),
        }
        try:
            if name == "get_market_structure":
                return self._market_structure(symbol, arguments)
            if name == "get_liquidity_map":
                return self._liquidity(symbol, arguments)
            if name == "get_breakout_state":
                return self._breakout(symbol, arguments)
            if name == "get_gold_state":
                return self._gold_state(arguments)
            if name == "get_market_breadth":
                return self._breadth(arguments)
            if name == "get_sector_strength":
                return self._sectors(arguments)
            if name == "get_relative_strength":
                return self._relative_strength(symbol, arguments)
            if name == "get_recent_news":
                return await self._recent_news(symbol, observed_at, arguments)
            if name == "get_setup_candidates":
                return self._setup_candidates(arguments)
            if name == "get_setup_candidate":
                return self._setup_candidate(symbol, arguments)
            if name == "get_data_health":
                return await self._data_health(arguments)
            if name == "get_why_moved_evidence":
                return await self._why_moved_evidence(symbol, observed_at, arguments)
            raise KeyError(name)
        except (KeyError, LookupError, RuntimeError, ValueError) as exc:
            return AIToolResult(
                name=name,
                arguments=arguments,
                succeeded=False,
                observed_at=observed_at,
                output={},
                limitations=[f"{name} is unavailable for the requested scope."],
                error=str(exc)[:240],
            )

    @staticmethod
    def _require_symbol(symbol: str | None) -> str:
        if not symbol:
            raise ValueError("an instrument is required")
        return symbol.strip().upper()

    def _market_structure(
        self, symbol: str | None, arguments: dict[str, str | int | bool | None]
    ) -> AIToolResult:
        normalized = self._require_symbol(symbol)
        snapshot = self._structure.snapshot(normalized, Timeframe.M15)
        multi = self._structure.multi_timeframe(normalized)
        citation = _citation(
            identifier=f"structure:{normalized}:{snapshot.as_of.isoformat()}",
            tool_name="get_market_structure",
            label=f"{normalized} confirmed market structure",
            source="market_structure_engine",
            reference=f"/api/v1/structure/{normalized}/multi-timeframe",
            as_of=snapshot.as_of,
            freshness=snapshot.freshness,
            quality=snapshot.data_quality,
        )
        return AIToolResult(
            name="get_market_structure",
            arguments=arguments,
            succeeded=True,
            observed_at=snapshot.as_of,
            output={
                "instrument": normalized,
                "timeframe": snapshot.timeframe.value,
                "higher_timeframe": multi.higher_timeframe,
                "intraday": multi.intraday,
                "lower_timeframe": multi.lower_timeframe,
                "alignment": multi.alignment,
                "summary": multi.summary,
                "external_structure": snapshot.external_structure.value,
                "internal_structure": snapshot.internal_structure.value,
                "regime": snapshot.regime.value,
                "breakout_state": snapshot.breakout_state.value,
                "last_bos": (
                    snapshot.last_bos.model_dump(mode="json") if snapshot.last_bos else None
                ),
                "last_choch": (
                    snapshot.last_choch.model_dump(mode="json") if snapshot.last_choch else None
                ),
                "engine_version": snapshot.engine_version,
                "freshness": snapshot.freshness.value,
                "quality": snapshot.data_quality.value,
            },
            citations=[citation],
        )

    def _liquidity(
        self, symbol: str | None, arguments: dict[str, str | int | bool | None]
    ) -> AIToolResult:
        normalized = self._require_symbol(symbol)
        snapshot = self._structure.snapshot(normalized, Timeframe.M15)
        levels = sorted(
            self._structure.liquidity_levels(normalized, Timeframe.M15),
            key=lambda item: (item.strength, item.confirmed_at),
            reverse=True,
        )[:8]
        events = self._structure.liquidity_events(normalized, Timeframe.M15, 5)
        citation = _citation(
            identifier=f"liquidity:{normalized}:{snapshot.as_of.isoformat()}",
            tool_name="get_liquidity_map",
            label=f"{normalized} structural liquidity",
            source="liquidity_engine",
            reference=f"/api/v1/structure/{normalized}/liquidity",
            as_of=snapshot.as_of,
            freshness=snapshot.freshness,
            quality=snapshot.data_quality,
        )
        return AIToolResult(
            name="get_liquidity_map",
            arguments=arguments,
            succeeded=True,
            observed_at=snapshot.as_of,
            output={
                "instrument": normalized,
                "scope": "STRUCTURAL_LIQUIDITY",
                "levels": [item.model_dump(mode="json") for item in levels],
                "recent_events": [item.model_dump(mode="json") for item in events],
                "freshness": snapshot.freshness.value,
                "quality": snapshot.data_quality.value,
            },
            citations=[citation],
            limitations=[
                "Structural liquidity is inferred from confirmed price behavior; it is not an "
                "exchange order-book claim."
            ],
        )

    def _breakout(
        self, symbol: str | None, arguments: dict[str, str | int | bool | None]
    ) -> AIToolResult:
        normalized = self._require_symbol(symbol)
        snapshot = self._structure.snapshot(normalized, Timeframe.M15)
        events = self._structure.breakout_events(normalized, Timeframe.M15, 5)
        citation = _citation(
            identifier=f"breakout:{normalized}:{snapshot.as_of.isoformat()}",
            tool_name="get_breakout_state",
            label=f"{normalized} breakout state",
            source="breakout_engine",
            reference=f"/api/v1/structure/{normalized}/breakouts",
            as_of=snapshot.as_of,
            freshness=snapshot.freshness,
            quality=snapshot.data_quality,
        )
        return AIToolResult(
            name="get_breakout_state",
            arguments=arguments,
            succeeded=True,
            observed_at=snapshot.as_of,
            output={
                "instrument": normalized,
                "state": snapshot.breakout_state.value,
                "events": [item.model_dump(mode="json") for item in events],
                "freshness": snapshot.freshness.value,
                "quality": snapshot.data_quality.value,
            },
            citations=[citation],
            limitations=["Breakout Quality is a deterministic score, not a success probability."],
        )

    def _gold_state(self, arguments: dict[str, str | int | bool | None]) -> AIToolResult:
        state = self._gold.state()
        analysis = self._gold.analysis()
        citation = _citation(
            identifier=f"gold:{state.as_of.isoformat()}",
            tool_name="get_gold_state",
            label="Gold normalized market state",
            source="gold_intelligence_engine",
            reference="/api/v1/gold/state",
            as_of=state.as_of,
            freshness=state.freshness,
            quality=state.data_quality,
        )
        return AIToolResult(
            name="get_gold_state",
            arguments=arguments,
            succeeded=True,
            observed_at=state.as_of,
            output={
                "instrument": state.instrument,
                "price": str(state.quote.value) if state.quote else None,
                "price_change_percent": (
                    str(state.price_change_percent)
                    if state.price_change_percent is not None
                    else None
                ),
                "higher_timeframe": (
                    state.structure.higher_timeframe if state.structure else "UNKNOWN"
                ),
                "intraday": state.structure.intraday if state.structure else "UNKNOWN",
                "regime": state.spot_state.regime.value if state.spot_state else "UNKNOWN",
                "breakout": state.breakout.model_dump(mode="json"),
                "macro": state.macro.model_dump(mode="json"),
                "event_mode": state.event_mode.model_dump(mode="json"),
                "deterministic_analysis": analysis.model_dump(mode="json"),
                "freshness": state.freshness.value,
                "quality": state.data_quality.value,
            },
            citations=[citation],
            limitations=state.limitations,
        )

    def _breadth(self, arguments: dict[str, str | int | bool | None]) -> AIToolResult:
        breadth = self._india.breadth()
        citation = _citation(
            identifier=f"breadth:{breadth.as_of.isoformat()}",
            tool_name="get_market_breadth",
            label="India observed-universe breadth",
            source="india_breadth_engine",
            reference="/api/v1/india/breadth",
            as_of=breadth.as_of,
            freshness=breadth.freshness,
            quality=breadth.quality,
        )
        return AIToolResult(
            name="get_market_breadth",
            arguments=arguments,
            succeeded=True,
            observed_at=breadth.as_of,
            output=breadth.model_dump(mode="json"),
            citations=[citation],
            limitations=[breadth.reason] if breadth.reason else [],
        )

    def _sectors(self, arguments: dict[str, str | int | bool | None]) -> AIToolResult:
        sectors = self._india.sectors()
        citation = _citation(
            identifier=f"sectors:{sectors.as_of.isoformat()}",
            tool_name="get_sector_strength",
            label="India sector rotation",
            source="india_sector_rotation_engine",
            reference="/api/v1/india/sectors",
            as_of=sectors.as_of,
            freshness=(
                sectors.rankings[0].freshness if sectors.rankings else Freshness.UNAVAILABLE
            ),
            quality=(sectors.rankings[0].quality if sectors.rankings else DataQuality.UNAVAILABLE),
        )
        payload = sectors.model_dump(mode="json")
        payload["rankings"] = payload["rankings"][:8]
        return AIToolResult(
            name="get_sector_strength",
            arguments=arguments,
            succeeded=True,
            observed_at=sectors.as_of,
            output=payload,
            citations=[citation],
            limitations=[sectors.reason] if sectors.reason else [],
        )

    def _relative_strength(
        self, symbol: str | None, arguments: dict[str, str | int | bool | None]
    ) -> AIToolResult:
        normalized = self._require_symbol(symbol)
        relative = self._india.relative_strength(normalized)
        freshness = self._india.state().freshness
        quality = self._india.state().quality
        citation = _citation(
            identifier=f"relative:{normalized}:{relative.as_of.isoformat()}",
            tool_name="get_relative_strength",
            label=f"{normalized} relative strength",
            source="india_relative_strength_engine",
            reference=f"/api/v1/india/relative-strength/{normalized}",
            as_of=relative.as_of,
            freshness=freshness,
            quality=quality,
        )
        return AIToolResult(
            name="get_relative_strength",
            arguments=arguments,
            succeeded=True,
            observed_at=relative.as_of,
            output=relative.model_dump(mode="json"),
            citations=[citation],
            limitations=relative.missing_components,
        )

    async def _recent_news(
        self,
        symbol: str | None,
        as_of: datetime,
        arguments: dict[str, str | int | bool | None],
    ) -> AIToolResult:
        scope = "GOLD" if symbol == "XAUUSD" else "INDIA" if symbol else "ALL"
        feed = await self._news.feed(
            as_of=as_of,
            scope=scope,
            assets=[symbol] if symbol else None,
            limit=5,
        )
        capability = feed.capability
        citation = _citation(
            identifier=f"news:{scope}:{feed.as_of.isoformat()}",
            tool_name="get_recent_news",
            label=f"{scope.title()} normalized news feed",
            source=capability.provider or "news_unconfigured",
            reference="/api/v1/news",
            as_of=feed.as_of,
            freshness=capability.freshness,
            quality=capability.quality,
        )
        return AIToolResult(
            name="get_recent_news",
            arguments=arguments,
            succeeded=True,
            observed_at=feed.as_of,
            output={
                "availability": feed.availability.value,
                "untrusted_external_content": True,
                "articles": [
                    {
                        "id": item.id,
                        "title": item.title,
                        "source": item.source,
                        "published_at": item.published_at.isoformat(),
                        "category": item.category.value,
                        "materiality": item.materiality.value,
                        "evidence_quality": item.evidence_quality.value,
                        "affected_assets": item.affected_assets,
                    }
                    for item in feed.articles
                ],
                "reason": feed.reason,
            },
            citations=[citation],
            limitations=[feed.reason] if feed.reason else [],
        )

    def _setup_candidates(self, arguments: dict[str, str | int | bool | None]) -> AIToolResult:
        feed = self._setups.feed(limit=5)
        quality = (
            DataQuality.SUSPECT
            if feed.availability is Availability.PARTIAL
            else DataQuality.VALID
            if feed.availability is Availability.AVAILABLE
            else DataQuality.UNAVAILABLE
        )
        citation = _citation(
            identifier=f"setups:{feed.as_of.isoformat()}",
            tool_name="get_setup_candidates",
            label="Ranked setup candidates",
            source="setup_scanner_engine",
            reference="/api/v1/setups",
            as_of=feed.as_of,
            freshness=(feed.candidates[0].freshness if feed.candidates else Freshness.UNAVAILABLE),
            quality=quality,
        )
        return AIToolResult(
            name="get_setup_candidates",
            arguments=arguments,
            succeeded=True,
            observed_at=feed.as_of,
            output={
                "availability": feed.availability.value,
                "scanned_instruments": feed.scanned_instruments,
                "candidates": [item.model_dump(mode="json") for item in feed.candidates],
                "reason": feed.reason,
            },
            citations=[citation],
            limitations=[feed.reason] if feed.reason else [],
        )

    def _setup_candidate(
        self, symbol: str | None, arguments: dict[str, str | int | bool | None]
    ) -> AIToolResult:
        normalized = self._require_symbol(symbol)
        candidate = self._setups.candidate(normalized)
        citation = _citation(
            identifier=f"setup:{normalized}:{candidate.as_of.isoformat()}",
            tool_name="get_setup_candidate",
            label=f"{normalized} setup assessment",
            source="setup_scanner_engine",
            reference=f"/api/v1/setups/{normalized}",
            as_of=candidate.as_of,
            freshness=candidate.freshness,
            quality=candidate.quality,
        )
        return AIToolResult(
            name="get_setup_candidate",
            arguments=arguments,
            succeeded=True,
            observed_at=candidate.as_of,
            output=candidate.model_dump(mode="json"),
            citations=[citation],
            limitations=candidate.limitations,
        )

    async def _data_health(self, arguments: dict[str, str | int | bool | None]) -> AIToolResult:
        async with self._session_factory() as session:
            records = list(
                (
                    await session.scalars(
                        select(DataSourceHealth).order_by(
                            DataSourceHealth.provider, DataSourceHealth.capability
                        )
                    )
                ).all()
            )
        observed_at = max(
            (_utc(item.last_update_at) for item in records if item.last_update_at),
            default=datetime.now(UTC),
        )
        citation = _citation(
            identifier=f"health:{observed_at.isoformat()}",
            tool_name="get_data_health",
            label="Data-source health",
            source="data_quality_engine",
            reference="/api/v1/system/data-health",
            as_of=observed_at,
            freshness=Freshness.HISTORICAL,
            quality=DataQuality.VALID if records else DataQuality.UNAVAILABLE,
        )
        sources = [
            {
                "provider": item.provider,
                "capability": item.capability,
                "status": item.status,
                "last_update_at": (
                    _utc(item.last_update_at).isoformat() if item.last_update_at else None
                ),
                "message": item.message,
                "consecutive_failures": item.consecutive_failures,
            }
            for item in records
        ]
        return AIToolResult(
            name="get_data_health",
            arguments=arguments,
            succeeded=True,
            observed_at=observed_at,
            output={"sources": sources, "source_count": len(sources)},
            citations=[citation],
            limitations=[]
            if records
            else ["No persisted data-source health records are available."],
        )

    async def _why_moved_evidence(
        self,
        symbol: str | None,
        as_of: datetime,
        arguments: dict[str, str | int | bool | None],
    ) -> AIToolResult:
        normalized = self._require_symbol(symbol)
        result = await self._why_moved.analyze(
            normalized,
            AttributionWindow.H1,
            as_of=as_of,
        )
        citation = _citation(
            identifier=f"why:{normalized}:{result.as_of.isoformat()}",
            tool_name="get_why_moved_evidence",
            label=f"{normalized} one-hour move attribution",
            source="why_moved_engine",
            reference=f"/api/v1/why-moved/{normalized}?window=1h",
            as_of=result.as_of,
            freshness=result.price_move.freshness,
            quality=result.price_move.quality,
        )
        return AIToolResult(
            name="get_why_moved_evidence",
            arguments=arguments,
            succeeded=True,
            observed_at=result.as_of,
            output=result.model_dump(mode="json"),
            citations=[citation],
            limitations=result.limitations,
        )
