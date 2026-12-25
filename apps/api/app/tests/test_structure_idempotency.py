from decimal import Decimal
from uuid import uuid4

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.engines.market_structure import MarketStructureEngine, get_engine_config
from app.engines.market_structure.schemas import StructureEvent
from app.models.instrument import Instrument
from app.models.structure import StructureEventRecord
from app.providers.demo import DemoMarketDataProvider
from app.schemas.common import Timeframe
from app.services.instruments import seed_instrument_registry
from app.services.structure import StructureService


async def test_replayed_duplicate_events_are_persisted_once(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    provider = DemoMarketDataProvider()
    candles = await provider.get_candles("XAUUSD", Timeframe.M5, 240)
    engine = MarketStructureEngine(
        instrument="XAUUSD",
        timeframe=Timeframe.M5,
        config=get_engine_config("GOLD"),
        tick_size=Decimal("0.01"),
    )
    engine.replay(candles)
    event = StructureEvent.model_validate(
        {
            "id": str(uuid4()),
            "instrument": "XAUUSD",
            "timeframe": "5m",
            "event_type": "BULLISH_BOS",
            "structure_class": "INTERNAL",
            "broken_swing_id": str(uuid4()),
            "broken_level": "2000",
            "break_close": "2001",
            "penetration_atr": "0.5",
            "relative_volume": None,
            "acceptance": "ACCEPTED_ABOVE",
            "quality": 80,
            "occurred_at": candles[-1].timestamp,
            "confirmed_at": candles[-1].timestamp,
            "engine_version": engine.snapshot().engine_version,
        }
    )
    engine.state.structure_events.append(event)
    engine.state.structure_events.append(engine.state.structure_events[0])
    service = StructureService(session_factory)
    async with session_factory() as session:
        await seed_instrument_registry(session)
        instrument = await session.scalar(select(Instrument).where(Instrument.symbol == "XAUUSD"))
        assert instrument is not None
        await service._persist_engine(session, instrument.id, engine)
        await session.commit()
        await service._persist_engine(session, instrument.id, engine)
        await session.commit()
        count = await session.scalar(select(func.count()).select_from(StructureEventRecord))
        assert count == len({item.id for item in engine.state.structure_events})
