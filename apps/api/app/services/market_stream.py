from __future__ import annotations

import asyncio
from contextlib import suppress
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import UUID

import structlog
from redis.asyncio import Redis
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.engines.data_quality import DataQualityEngine, DataQualityError
from app.models.instrument import Instrument
from app.models.market_data import Candle, Quote
from app.observability.metrics import MetricsRegistry
from app.providers.base import MarketDataProvider
from app.providers.resilient import ResilientMarketDataProvider
from app.schemas.common import DataMode, Timeframe
from app.schemas.market_data import NormalizedCandle, NormalizedQuote
from app.services.gold import GoldIntelligenceService
from app.services.health import record_source_health
from app.services.india import IndiaIntelligenceService
from app.services.instruments import seed_instrument_registry
from app.services.setups import SetupScannerService
from app.services.structure import StructureService
from app.websocket.hub import WebSocketHub

logger = structlog.get_logger(__name__)


class MarketStreamService:
    def __init__(
        self,
        provider: MarketDataProvider,
        session_factory: async_sessionmaker[AsyncSession],
        redis: Redis | None,
        quality_engine: DataQualityEngine,
        hub: WebSocketHub,
        max_candle_limit: int,
        live_history_bootstrap_limit: int = 240,
        structure_service: StructureService | None = None,
        gold_service: GoldIntelligenceService | None = None,
        india_service: IndiaIntelligenceService | None = None,
        setup_scanner_service: SetupScannerService | None = None,
        metrics: MetricsRegistry | None = None,
        reconnect_initial_seconds: float = 1.0,
        reconnect_max_seconds: float = 30.0,
        quote_stale_after_seconds: int = 15,
    ) -> None:
        self._quote_stale_after_seconds = quote_stale_after_seconds
        self.provider = provider
        self._session_factory = session_factory
        self._redis = redis
        self._quality = quality_engine
        self._hub = hub
        self._max_candle_limit = max_candle_limit
        self._live_history_bootstrap_limit = live_history_bootstrap_limit
        self._structure = structure_service
        self._gold = gold_service
        self._india = india_service
        self._setups = setup_scanner_service
        self._metrics = metrics
        self._reconnect_initial_seconds = reconnect_initial_seconds
        self._reconnect_max_seconds = reconnect_max_seconds
        self._instrument_ids: dict[str, UUID] = {}
        self._current_quotes: dict[str, NormalizedQuote] = {}
        self._last_health_write: datetime | None = None
        self._task: asyncio.Task[None] | None = None
        self._reconnect_count = 0
        self._last_stream_error: str | None = None

    async def initialize(self) -> None:
        async with self._session_factory() as session:
            target = self._target_data_mode
            for model in (Candle, Quote):
                foreign = await session.scalar(
                    select(model.id).where(model.data_mode != target).limit(1)
                )
                if foreign is not None:
                    raise RuntimeError(
                        "Data mode isolation: use a separate database for live and demo operation"
                    )
            await seed_instrument_registry(session)
            instruments = list((await session.scalars(select(Instrument))).all())
            self._instrument_ids = {
                instrument.symbol: instrument.id
                for instrument in instruments
                if self.provider.supports(instrument.symbol)
            }
            await self._seed_demo_history(session)
            await self._seed_live_history(session)
            await self.provider.resume_from(await self._latest_candle_cursors(session))
            await record_source_health(
                session,
                provider=self.provider.descriptor.name,
                capability="market_data",
                status="HISTORICAL" if self.provider.descriptor.is_demo else "CONNECTING",
                latency_ms=None,
                message=(
                    "Deterministic demo replay; not live market data."
                    if self.provider.descriptor.is_demo
                    else "Provider initialization complete."
                ),
                details={"data_mode": "demo" if self.provider.descriptor.is_demo else "live"},
            )
            await session.commit()
        if self._structure is not None:
            await self._structure.initialize()
        if self._gold is not None:
            await self._gold.initialize()
        if self._india is not None:
            await self._india.initialize()

    async def _latest_candle_cursors(self, session: AsyncSession) -> dict[str, datetime]:
        rows = (
            await session.execute(
                select(Instrument.symbol, func.max(Candle.timestamp))
                .join(Candle, Candle.instrument_id == Instrument.id)
                .where(
                    Candle.timeframe == Timeframe.M5.value,
                    Candle.data_mode == self._target_data_mode,
                )
                .group_by(Instrument.symbol)
            )
        ).all()
        return {symbol: timestamp for symbol, timestamp in rows if timestamp is not None}

    async def _seed_demo_history(self, session: AsyncSession) -> None:
        if not self.provider.descriptor.is_demo:
            return
        for symbol, instrument_id in self._instrument_ids.items():
            for timeframe in Timeframe:
                existing_timestamps = set(
                    (
                        await session.scalars(
                            select(Candle.timestamp)
                            .where(
                                Candle.instrument_id == instrument_id,
                                Candle.timeframe == timeframe.value,
                            )
                            .order_by(Candle.timestamp.desc())
                            .limit(240)
                        )
                    ).all()
                )
                if len(existing_timestamps) >= 240:
                    continue
                candles = await self.provider.get_candles(symbol, timeframe, 240)
                for candle in candles:
                    self._quality.validate_candle(candle)
                    comparable_timestamp = (
                        candle.timestamp.replace(tzinfo=None)
                        if existing_timestamps and next(iter(existing_timestamps)).tzinfo is None
                        else candle.timestamp
                    )
                    if comparable_timestamp not in existing_timestamps:
                        session.add(self._candle_model(instrument_id, candle))
            await session.commit()

    async def _seed_live_history(self, session: AsyncSession) -> None:
        """Hydrate validated live history before structure engines are initialized.

        A fresh live deployment must not derive levels from prior demo rows or wait for days of
        stream updates. Provider responses remain the source of truth; unavailable history is
        left unavailable rather than padded with replay candles.
        """
        if self.provider.descriptor.is_demo:
            return
        for symbol, instrument_id in self._instrument_ids.items():
            for timeframe in Timeframe:
                existing_count = int(
                    await session.scalar(
                        select(func.count(Candle.id)).where(
                            Candle.instrument_id == instrument_id,
                            Candle.timeframe == timeframe.value,
                            Candle.data_mode == DataMode.LIVE.value,
                        )
                    )
                    or 0
                )
                if existing_count >= self._live_history_bootstrap_limit:
                    continue
                candles = await self.provider.get_candles(
                    symbol, timeframe, self._live_history_bootstrap_limit
                )
                for candle in candles:
                    self._quality.validate_candle(candle)
                    await self._upsert_candle(session, instrument_id, candle)
            await session.commit()

    def start(self) -> None:
        if self._task is None:
            self._task = asyncio.create_task(self.run(), name="market-stream")

    @property
    def symbols(self) -> frozenset[str]:
        return frozenset(self._instrument_ids)

    async def stop(self) -> None:
        if self._task is None:
            return
        self._task.cancel()
        with suppress(asyncio.CancelledError):
            await self._task
        self._task = None

    async def run(self) -> None:
        symbols = sorted(self._instrument_ids)
        attempts = 0
        while True:
            try:
                if attempts:
                    async with self._session_factory() as session:
                        await self.provider.resume_from(await self._latest_candle_cursors(session))
                async for quote, candle in self.provider.stream_symbols(symbols):
                    attempts = 0
                    self._last_stream_error = None
                    await self.ingest_observation(quote, candle)
                raise RuntimeError("market-data stream ended unexpectedly")
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                attempts += 1
                self._reconnect_count += 1
                self._last_stream_error = type(exc).__name__
                if self._metrics is not None:
                    self._metrics.record_stream_reconnect()
                delay = min(
                    self._reconnect_max_seconds,
                    self._reconnect_initial_seconds * 2 ** min(attempts - 1, 10),
                )
                await logger.aexception(
                    "market_stream_reconnecting",
                    provider=self.provider.descriptor.name,
                    error_type=type(exc).__name__,
                    attempt=attempts,
                    retry_in_seconds=delay,
                )
                await self._record_failure(
                    f"{type(exc).__name__}; reconnect scheduled in {delay:g}s"
                )
                await asyncio.sleep(delay)

    async def ingest_observation(self, quote: NormalizedQuote, candle: NormalizedCandle) -> None:
        is_new_quote = True
        try:
            if (
                quote.instrument != candle.instrument
                or quote.data_mode.value != self._target_data_mode
                or candle.data_mode.value != self._target_data_mode
            ):
                raise DataQualityError(
                    "SOURCE_MISMATCH",
                    "Observation does not match the configured instrument or data mode",
                )
            try:
                validated_quote = await self._quality.validate_quote(quote)
            except DataQualityError as exc:
                if exc.code != "DUPLICATE_TICK" or quote.data_mode is not DataMode.LIVE:
                    raise
                is_new_quote = False
                validated_quote = self._age_quote(quote, self._quote_stale_after_seconds)
            validated_candle = self._quality.validate_candle(candle)
        except DataQualityError as exc:
            await self._record_failure(f"{exc.code}: {exc}")
            return

        instrument_id = self._instrument_ids[validated_quote.instrument]
        async with self._session_factory() as session:
            if is_new_quote:
                session.add(self._quote_model(instrument_id, validated_quote))
            is_new_candle = await self._upsert_candle(session, instrument_id, validated_candle)
            if self._should_write_health():
                await record_source_health(
                    session,
                    provider=self.provider.descriptor.name,
                    capability="market_data",
                    status=validated_quote.freshness.value,
                    latency_ms=validated_quote.latency_ms,
                    message=(
                        "Deterministic demo replay; not live market data."
                        if self.provider.descriptor.is_demo
                        else None
                    ),
                    details={"data_mode": validated_quote.data_mode.value},
                )
                self._last_health_write = datetime.now(UTC)
            await session.commit()

        if not is_new_candle:
            self._current_quotes[validated_quote.instrument] = validated_quote
            await self._cache_quote(validated_quote)
            await self._publish(
                "quote.update",
                validated_quote.instrument,
                validated_quote.model_dump(mode="json"),
            )
            return

        structure_updates: list[tuple[str, dict[str, object]]] = []
        if self._structure is not None and self._structure.supports(
            validated_candle.instrument, validated_candle.timeframe
        ):
            try:
                structure_updates = await self._structure.process_candle(validated_candle)
            except Exception as exc:
                await logger.aexception(
                    "structure_calculation_failed",
                    instrument=validated_candle.instrument,
                    timeframe=validated_candle.timeframe.value,
                    candle_timestamp=validated_candle.timestamp.isoformat(),
                    engine_version="2.0.0",
                    error_type=type(exc).__name__,
                )
                structure_updates = [
                    (
                        "structure.update",
                        {
                            "instrument": validated_candle.instrument,
                            "timeframe": validated_candle.timeframe.value,
                            "available": False,
                            "unavailable_reason": "STRUCTURE_DATA_TEMPORARILY_UNAVAILABLE",
                        },
                    )
                ]

        gold_updates: list[tuple[str, dict[str, object]]] = []
        if self._gold is not None:
            try:
                gold_updates = await self._gold.process_candle(validated_candle)
            except Exception as exc:
                await logger.aexception(
                    "gold_intelligence_calculation_failed",
                    instrument=validated_candle.instrument,
                    timeframe=validated_candle.timeframe.value,
                    candle_timestamp=validated_candle.timestamp.isoformat(),
                    engine_version="3.0.0",
                    error_type=type(exc).__name__,
                )
                if validated_candle.instrument == "XAUUSD":
                    gold_updates = [
                        (
                            "gold.state.update",
                            {
                                "instrument": "XAUUSD",
                                "available": False,
                                "unavailable_reason": "GOLD_INTELLIGENCE_TEMPORARILY_UNAVAILABLE",
                            },
                        )
                    ]

        india_updates: list[tuple[str, dict[str, object]]] = []
        if self._india is not None:
            try:
                india_updates = await self._india.process_candle(validated_candle)
            except Exception as exc:
                await logger.aexception(
                    "india_intelligence_calculation_failed",
                    instrument=validated_candle.instrument,
                    timeframe=validated_candle.timeframe.value,
                    candle_timestamp=validated_candle.timestamp.isoformat(),
                    engine_version="4.0.0",
                    error_type=type(exc).__name__,
                )
                if validated_candle.instrument == "NIFTY":
                    india_updates = [
                        (
                            "india.state.update",
                            {
                                "market": "INDIA",
                                "available": False,
                                "unavailable_reason": (
                                    "INDIA_INTELLIGENCE_TEMPORARILY_UNAVAILABLE"
                                ),
                            },
                        )
                    ]

        setup_updates: list[tuple[str, dict[str, object]]] = []
        if self._setups is not None:
            try:
                setup_updates = await self._setups.process_candle(validated_candle)
            except Exception as exc:
                await logger.aexception(
                    "setup_scanner_calculation_failed",
                    instrument=validated_candle.instrument,
                    timeframe=validated_candle.timeframe.value,
                    candle_timestamp=validated_candle.timestamp.isoformat(),
                    engine_version="6.0.0",
                    error_type=type(exc).__name__,
                )
                if validated_candle.instrument in {"XAUUSD", "NIFTY"}:
                    setup_updates = [
                        (
                            "setup.scan.update",
                            {
                                "available": False,
                                "unavailable_reason": "SETUP_SCANNER_TEMPORARILY_UNAVAILABLE",
                            },
                        )
                    ]

        self._current_quotes[validated_quote.instrument] = validated_quote
        await self._cache_quote(validated_quote)
        await self._publish(
            "quote.update", validated_quote.instrument, validated_quote.model_dump(mode="json")
        )
        await self._publish(
            "candle.update", validated_candle.instrument, validated_candle.model_dump(mode="json")
        )
        for event_type, payload in structure_updates:
            await self._publish(event_type, validated_candle.instrument, payload)
        for event_type, payload in gold_updates:
            await self._publish(event_type, validated_candle.instrument, payload)
        for event_type, payload in india_updates:
            await self._publish(event_type, validated_candle.instrument, payload)
        for event_type, payload in setup_updates:
            instrument = (
                str(payload.get("symbol", validated_candle.instrument))
                if event_type == "setup.candidate.update"
                else "SETUPS"
            )
            await self._publish(event_type, instrument, payload)

    def _should_write_health(self) -> bool:
        return self._last_health_write is None or datetime.now(
            UTC
        ) - self._last_health_write > timedelta(seconds=30)

    async def _record_failure(self, message: str) -> None:
        async with self._session_factory() as session:
            await record_source_health(
                session,
                provider=self.provider.descriptor.name,
                capability="market_data",
                status="UNAVAILABLE",
                latency_ms=None,
                message=message[:512],
                details={},
                failed=True,
            )
            await session.commit()
        self._last_health_write = None
        await self._publish(
            "data_health.update",
            "SYSTEM",
            {
                "provider": self.provider.descriptor.name,
                "status": "UNAVAILABLE",
                "message": message,
            },
        )

    @staticmethod
    def _age_quote(quote: NormalizedQuote, threshold_seconds: int = 15) -> NormalizedQuote:
        if quote.data_mode is DataMode.LIVE:
            freshness = DataQualityEngine.classify_freshness(
                quote.data_mode, quote.source_timestamp, threshold_seconds
            )
            return quote.model_copy(update={"freshness": freshness})
        return quote

    async def current_quote(self, symbol: str) -> NormalizedQuote:
        normalized = symbol.strip().upper()
        if not self.provider.supports(normalized):
            raise RuntimeError("Market feed is not configured for this instrument")
        if normalized not in self._instrument_ids:
            raise KeyError(normalized)
        cached = self._current_quotes.get(normalized)
        if cached is not None:
            return self._age_quote(cached, self._quote_stale_after_seconds)
        redis_value = await self._read_cached_quote(normalized)
        if redis_value is not None:
            self._current_quotes[normalized] = redis_value
            return self._age_quote(redis_value, self._quote_stale_after_seconds)
        quote = await self.provider.get_quote(normalized)
        self._current_quotes[normalized] = quote
        return quote

    async def candles(
        self, symbol: str, timeframe: Timeframe, limit: int
    ) -> list[NormalizedCandle]:
        normalized = symbol.strip().upper()
        if not self.provider.supports(normalized):
            raise RuntimeError("Market feed is not configured for this instrument")
        instrument_id = self._instrument_ids.get(normalized)
        if instrument_id is None:
            raise KeyError(normalized)
        bounded_limit = min(limit, self._max_candle_limit)
        async with self._session_factory() as session:
            statement = (
                select(Candle)
                .where(
                    Candle.instrument_id == instrument_id,
                    Candle.timeframe == timeframe.value,
                    Candle.data_mode == self._target_data_mode,
                )
                .order_by(Candle.timestamp.desc())
                .limit(bounded_limit)
            )
            records = list((await session.scalars(statement)).all())
        if len(records) < bounded_limit:
            return await self.provider.get_candles(normalized, timeframe, bounded_limit)
        return [self._normalized_candle(normalized, record) for record in reversed(records)]

    async def _upsert_candle(
        self, session: AsyncSession, instrument_id: UUID, candle: NormalizedCandle
    ) -> bool:
        statement = select(Candle).where(
            Candle.instrument_id == instrument_id,
            Candle.timeframe == candle.timeframe.value,
            Candle.timestamp == candle.timestamp,
            Candle.source == candle.source,
        )
        existing = await session.scalar(statement)
        if existing is None:
            session.add(self._candle_model(instrument_id, candle))
            return True
        if candle.data_mode is DataMode.LIVE:
            # Confirmed history must not silently diverge from already-derived structure.
            fields = ("open", "high", "low", "close", "volume")
            if any(getattr(existing, field) != getattr(candle, field) for field in fields):
                raise DataQualityError(
                    "CANDLE_REVISION",
                    "Provider revised a confirmed candle; reconciliation required",
                )
        existing.high = max(existing.high, candle.high)
        existing.low = min(existing.low, candle.low)
        existing.close = candle.close
        existing.volume = candle.volume
        existing.received_at = candle.received_at
        existing.latency_ms = candle.latency_ms
        existing.freshness = candle.freshness.value
        existing.quality = candle.quality.value
        return False

    async def _cache_quote(self, quote: NormalizedQuote) -> None:
        if self._redis is None:
            return
        try:
            await self._redis.set(
                f"market:quote:{quote.instrument}", quote.model_dump_json(), ex=60
            )
        except Exception:
            await logger.awarning("redis_quote_cache_write_failed")

    async def _read_cached_quote(self, symbol: str) -> NormalizedQuote | None:
        if self._redis is None:
            return None
        try:
            value = await self._redis.get(f"market:quote:{symbol}")
            quote = NormalizedQuote.model_validate_json(value) if value else None
            if quote is None or quote.data_mode.value != self._target_data_mode:
                return None
            return quote
        except Exception:
            await logger.awarning("redis_quote_cache_read_failed")
            return None

    async def _publish(self, event_type: str, instrument: str, payload: dict[str, object]) -> None:
        await self._hub.publish(event_type, instrument, payload)

    @property
    def is_running(self) -> bool:
        return self._task is not None and not self._task.done()

    @property
    def reconnect_count(self) -> int:
        return self._reconnect_count

    @property
    def last_stream_error(self) -> str | None:
        return self._last_stream_error

    @property
    def provider_state(self) -> dict[str, object]:
        if isinstance(self.provider, ResilientMarketDataProvider):
            return self.provider.state
        return {
            "active_provider": self.provider.descriptor.name,
            "failover_count": 0,
            "providers": [{"name": self.provider.descriptor.name, "circuit": "CLOSED"}],
        }

    @property
    def _target_data_mode(self) -> str:
        return DataMode.DEMO.value if self.provider.descriptor.is_demo else DataMode.LIVE.value

    @staticmethod
    def _quote_model(instrument_id: UUID, quote: NormalizedQuote) -> Quote:
        return Quote(
            instrument_id=instrument_id,
            value=quote.value,
            source=quote.source,
            source_timestamp=quote.source_timestamp,
            received_at=quote.received_at,
            latency_ms=quote.latency_ms,
            freshness=quote.freshness.value,
            quality=quote.quality.value,
            data_mode=quote.data_mode.value,
        )

    @staticmethod
    def _candle_model(instrument_id: UUID, candle: NormalizedCandle) -> Candle:
        return Candle(
            instrument_id=instrument_id,
            timeframe=candle.timeframe.value,
            timestamp=candle.timestamp,
            open=candle.open,
            high=candle.high,
            low=candle.low,
            close=candle.close,
            volume=candle.volume,
            source=candle.source,
            received_at=candle.received_at,
            latency_ms=candle.latency_ms,
            freshness=candle.freshness.value,
            quality=candle.quality.value,
            data_mode=candle.data_mode.value,
        )

    @staticmethod
    def _normalized_candle(symbol: str, candle: Candle) -> NormalizedCandle:
        timestamp = (
            candle.timestamp.replace(tzinfo=UTC)
            if candle.timestamp.tzinfo is None
            else candle.timestamp.astimezone(UTC)
        )
        received_at = (
            candle.received_at.replace(tzinfo=UTC)
            if candle.received_at.tzinfo is None
            else candle.received_at.astimezone(UTC)
        )
        return NormalizedCandle(
            instrument=symbol,
            timeframe=Timeframe(candle.timeframe),
            timestamp=timestamp,
            open=Decimal(candle.open),
            high=Decimal(candle.high),
            low=Decimal(candle.low),
            close=Decimal(candle.close),
            volume=Decimal(candle.volume) if candle.volume is not None else None,
            source=candle.source,
            received_at=received_at,
            latency_ms=candle.latency_ms,
            freshness=candle.freshness,
            quality=candle.quality,
            data_mode=candle.data_mode,
        )
