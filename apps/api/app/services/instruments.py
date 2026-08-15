from __future__ import annotations

from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.engines.market_structure.version import MARKET_STRUCTURE_ENGINE_VERSION
from app.models.instrument import Instrument, InstrumentMetadata
from app.schemas.common import Timeframe

DEFAULT_INSTRUMENTS: tuple[dict[str, object], ...] = (
    {
        "symbol": "XAUUSD",
        "display_name": "Gold Spot / U.S. Dollar",
        "exchange": None,
        "asset_class": "METAL",
        "market": "GLOBAL",
        "currency": "USD",
        "timezone": "UTC",
        "tick_size": Decimal("0.01"),
        "analysis_profile": "GOLD",
    },
    {
        "symbol": "NIFTY",
        "display_name": "NIFTY 50",
        "exchange": "NSE",
        "asset_class": "INDEX",
        "market": "INDIA",
        "currency": "INR",
        "timezone": "Asia/Kolkata",
        "tick_size": Decimal("0.05"),
        "analysis_profile": "INDIA_INDEX",
        "benchmark_symbol": "NIFTY",
    },
    {
        "symbol": "BANKNIFTY",
        "display_name": "NIFTY Bank",
        "exchange": "NSE",
        "asset_class": "INDEX",
        "market": "INDIA",
        "currency": "INR",
        "timezone": "Asia/Kolkata",
        "tick_size": Decimal("0.05"),
        "analysis_profile": "INDIA_INDEX",
        "sector": "BANKS",
        "benchmark_symbol": "NIFTY",
        "rotation_eligible": True,
    },
    {
        "symbol": "NIFTYIT",
        "display_name": "NIFTY IT",
        "exchange": "NSE",
        "asset_class": "SECTOR_INDEX",
        "market": "INDIA",
        "currency": "INR",
        "timezone": "Asia/Kolkata",
        "tick_size": Decimal("0.05"),
        "analysis_profile": "INDIA_INDEX",
        "sector": "IT",
        "benchmark_symbol": "NIFTY",
        "rotation_eligible": True,
    },
    {
        "symbol": "NIFTYAUTO",
        "display_name": "NIFTY Auto",
        "exchange": "NSE",
        "asset_class": "SECTOR_INDEX",
        "market": "INDIA",
        "currency": "INR",
        "timezone": "Asia/Kolkata",
        "tick_size": Decimal("0.05"),
        "analysis_profile": "INDIA_INDEX",
        "sector": "AUTO",
        "benchmark_symbol": "NIFTY",
        "rotation_eligible": True,
    },
    {
        "symbol": "NIFTYPHARMA",
        "display_name": "NIFTY Pharma",
        "exchange": "NSE",
        "asset_class": "SECTOR_INDEX",
        "market": "INDIA",
        "currency": "INR",
        "timezone": "Asia/Kolkata",
        "tick_size": Decimal("0.05"),
        "analysis_profile": "INDIA_INDEX",
        "sector": "PHARMA",
        "benchmark_symbol": "NIFTY",
        "rotation_eligible": True,
    },
    {
        "symbol": "NIFTYMETAL",
        "display_name": "NIFTY Metal",
        "exchange": "NSE",
        "asset_class": "SECTOR_INDEX",
        "market": "INDIA",
        "currency": "INR",
        "timezone": "Asia/Kolkata",
        "tick_size": Decimal("0.05"),
        "analysis_profile": "INDIA_INDEX",
        "sector": "METAL",
        "benchmark_symbol": "NIFTY",
        "rotation_eligible": True,
    },
    {
        "symbol": "RELIANCE",
        "display_name": "Reliance Industries",
        "exchange": "NSE",
        "asset_class": "EQUITY",
        "market": "INDIA",
        "currency": "INR",
        "timezone": "Asia/Kolkata",
        "tick_size": Decimal("0.05"),
        "analysis_profile": "INDIA_EQUITY",
        "sector": "ENERGY",
        "benchmark_symbol": "NIFTY",
        "breadth_eligible": True,
    },
    {
        "symbol": "HDFCBANK",
        "display_name": "HDFC Bank",
        "exchange": "NSE",
        "asset_class": "EQUITY",
        "market": "INDIA",
        "currency": "INR",
        "timezone": "Asia/Kolkata",
        "tick_size": Decimal("0.05"),
        "analysis_profile": "INDIA_EQUITY",
        "sector": "BANKS",
        "benchmark_symbol": "NIFTY",
        "sector_benchmark_symbol": "BANKNIFTY",
        "breadth_eligible": True,
    },
    {
        "symbol": "ICICIBANK",
        "display_name": "ICICI Bank",
        "exchange": "NSE",
        "asset_class": "EQUITY",
        "market": "INDIA",
        "currency": "INR",
        "timezone": "Asia/Kolkata",
        "tick_size": Decimal("0.05"),
        "analysis_profile": "INDIA_EQUITY",
        "sector": "BANKS",
        "benchmark_symbol": "NIFTY",
        "sector_benchmark_symbol": "BANKNIFTY",
        "breadth_eligible": True,
    },
    {
        "symbol": "SBIN",
        "display_name": "State Bank of India",
        "exchange": "NSE",
        "asset_class": "EQUITY",
        "market": "INDIA",
        "currency": "INR",
        "timezone": "Asia/Kolkata",
        "tick_size": Decimal("0.05"),
        "analysis_profile": "INDIA_EQUITY",
        "sector": "BANKS",
        "benchmark_symbol": "NIFTY",
        "sector_benchmark_symbol": "BANKNIFTY",
        "breadth_eligible": True,
    },
    {
        "symbol": "TCS",
        "display_name": "Tata Consultancy Services",
        "exchange": "NSE",
        "asset_class": "EQUITY",
        "market": "INDIA",
        "currency": "INR",
        "timezone": "Asia/Kolkata",
        "tick_size": Decimal("0.05"),
        "analysis_profile": "INDIA_EQUITY",
        "sector": "IT",
        "benchmark_symbol": "NIFTY",
        "sector_benchmark_symbol": "NIFTYIT",
        "breadth_eligible": True,
    },
    {
        "symbol": "INFY",
        "display_name": "Infosys",
        "exchange": "NSE",
        "asset_class": "EQUITY",
        "market": "INDIA",
        "currency": "INR",
        "timezone": "Asia/Kolkata",
        "tick_size": Decimal("0.05"),
        "analysis_profile": "INDIA_EQUITY",
        "sector": "IT",
        "benchmark_symbol": "NIFTY",
        "sector_benchmark_symbol": "NIFTYIT",
        "breadth_eligible": True,
    },
    {
        "symbol": "MARUTI",
        "display_name": "Maruti Suzuki India",
        "exchange": "NSE",
        "asset_class": "EQUITY",
        "market": "INDIA",
        "currency": "INR",
        "timezone": "Asia/Kolkata",
        "tick_size": Decimal("0.05"),
        "analysis_profile": "INDIA_EQUITY",
        "sector": "AUTO",
        "benchmark_symbol": "NIFTY",
        "sector_benchmark_symbol": "NIFTYAUTO",
        "breadth_eligible": True,
    },
    {
        "symbol": "TATAMOTORS",
        "display_name": "Tata Motors",
        "exchange": "NSE",
        "asset_class": "EQUITY",
        "market": "INDIA",
        "currency": "INR",
        "timezone": "Asia/Kolkata",
        "tick_size": Decimal("0.05"),
        "analysis_profile": "INDIA_EQUITY",
        "sector": "AUTO",
        "benchmark_symbol": "NIFTY",
        "sector_benchmark_symbol": "NIFTYAUTO",
        "breadth_eligible": True,
    },
    {
        "symbol": "SUNPHARMA",
        "display_name": "Sun Pharmaceutical Industries",
        "exchange": "NSE",
        "asset_class": "EQUITY",
        "market": "INDIA",
        "currency": "INR",
        "timezone": "Asia/Kolkata",
        "tick_size": Decimal("0.05"),
        "analysis_profile": "INDIA_EQUITY",
        "sector": "PHARMA",
        "benchmark_symbol": "NIFTY",
        "sector_benchmark_symbol": "NIFTYPHARMA",
        "breadth_eligible": True,
    },
    {
        "symbol": "DRREDDY",
        "display_name": "Dr. Reddy's Laboratories",
        "exchange": "NSE",
        "asset_class": "EQUITY",
        "market": "INDIA",
        "currency": "INR",
        "timezone": "Asia/Kolkata",
        "tick_size": Decimal("0.05"),
        "analysis_profile": "INDIA_EQUITY",
        "sector": "PHARMA",
        "benchmark_symbol": "NIFTY",
        "sector_benchmark_symbol": "NIFTYPHARMA",
        "breadth_eligible": True,
    },
    {
        "symbol": "TATASTEEL",
        "display_name": "Tata Steel",
        "exchange": "NSE",
        "asset_class": "EQUITY",
        "market": "INDIA",
        "currency": "INR",
        "timezone": "Asia/Kolkata",
        "tick_size": Decimal("0.05"),
        "analysis_profile": "INDIA_EQUITY",
        "sector": "METAL",
        "benchmark_symbol": "NIFTY",
        "sector_benchmark_symbol": "NIFTYMETAL",
        "breadth_eligible": True,
    },
    {
        "symbol": "HINDALCO",
        "display_name": "Hindalco Industries",
        "exchange": "NSE",
        "asset_class": "EQUITY",
        "market": "INDIA",
        "currency": "INR",
        "timezone": "Asia/Kolkata",
        "tick_size": Decimal("0.05"),
        "analysis_profile": "INDIA_EQUITY",
        "sector": "METAL",
        "benchmark_symbol": "NIFTY",
        "sector_benchmark_symbol": "NIFTYMETAL",
        "breadth_eligible": True,
    },
)

STRUCTURE_ENABLED_SYMBOLS = frozenset(
    {
        "XAUUSD",
        "NIFTY",
        "BANKNIFTY",
        "RELIANCE",
        "HDFCBANK",
        "ICICIBANK",
        "SBIN",
        "TCS",
        "INFY",
        "MARUTI",
        "TATAMOTORS",
        "SUNPHARMA",
        "DRREDDY",
        "TATASTEEL",
        "HINDALCO",
    }
)
PHASE_6_STRUCTURE_SYMBOLS = STRUCTURE_ENABLED_SYMBOLS - {"XAUUSD", "NIFTY", "BANKNIFTY"}

INSTRUMENT_FIELDS = (
    "symbol",
    "display_name",
    "exchange",
    "asset_class",
    "market",
    "currency",
    "timezone",
    "tick_size",
    "analysis_profile",
)


def _metadata_attributes(definition: dict[str, object]) -> dict[str, object]:
    symbol = str(definition["symbol"])
    india = definition["market"] == "INDIA"
    return {
        "phase": (
            3
            if symbol == "XAUUSD"
            else 6
            if symbol in PHASE_6_STRUCTURE_SYMBOLS
            else 4
            if india
            else 2
        ),
        "deterministic_market_structure": symbol in STRUCTURE_ENABLED_SYMBOLS,
        "market_structure_engine": MARKET_STRUCTURE_ENGINE_VERSION,
        "gold_intelligence": symbol == "XAUUSD",
        "india_intelligence": india,
        "sector": definition.get("sector"),
        "benchmark_symbol": definition.get("benchmark_symbol"),
        "sector_benchmark_symbol": definition.get("sector_benchmark_symbol"),
        "breadth_eligible": bool(definition.get("breadth_eligible", False)),
        "rotation_eligible": bool(definition.get("rotation_eligible", False)),
        "demo_fixture": True,
    }


async def seed_instrument_registry(session: AsyncSession) -> None:
    existing = {
        instrument.symbol: instrument
        for instrument in await session.scalars(
            select(Instrument).options(selectinload(Instrument.metadata_record))
        )
    }
    timeframes = [timeframe.value for timeframe in Timeframe]
    for definition in DEFAULT_INSTRUMENTS:
        symbol = str(definition["symbol"])
        instrument = existing.get(symbol)
        if instrument is not None:
            instrument.analysis_profile = str(definition["analysis_profile"])
            metadata = instrument.metadata_record
            if metadata is None:
                metadata = InstrumentMetadata(instrument_id=instrument.id)
                instrument.metadata_record = metadata
            metadata.provider_symbols = {**metadata.provider_symbols, "demo_replay": symbol}
            metadata.supported_timeframes = timeframes
            metadata.attributes = {
                **metadata.attributes,
                **_metadata_attributes(definition),
            }
            continue
        instrument = Instrument(**{field: definition[field] for field in INSTRUMENT_FIELDS})
        instrument.metadata_record = InstrumentMetadata(
            provider_symbols={"demo_replay": symbol},
            supported_timeframes=timeframes,
            attributes=_metadata_attributes(definition),
        )
        session.add(instrument)
    await session.commit()


async def list_instruments(session: AsyncSession) -> list[Instrument]:
    statement = (
        select(Instrument)
        .options(selectinload(Instrument.metadata_record))
        .where(Instrument.enabled.is_(True))
        .order_by(Instrument.market, Instrument.symbol)
    )
    return list((await session.scalars(statement)).all())


async def get_instrument(session: AsyncSession, symbol: str) -> Instrument | None:
    statement = (
        select(Instrument)
        .options(selectinload(Instrument.metadata_record))
        .where(Instrument.symbol == symbol.strip().upper(), Instrument.enabled.is_(True))
    )
    instrument: Instrument | None = await session.scalar(statement)
    return instrument
