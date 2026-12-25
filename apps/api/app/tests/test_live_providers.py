from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.providers.composite_live import TwelveDataUpstoxMarketDataProvider
from app.providers.twelve_data import TwelveDataMarketDataProvider
from app.providers.upstox import UpstoxMarketDataProvider
from app.schemas.common import DataMode, Freshness, Timeframe


@pytest.mark.asyncio
async def test_twelve_data_uses_source_timestamps_and_excludes_active_candle() -> None:
    now = datetime.now(UTC)
    completed = now - timedelta(minutes=10)
    active = now - timedelta(minutes=1)

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/quote":
            return httpx.Response(
                200,
                json={"status": "ok", "close": "3321.45", "timestamp": now.isoformat()},
            )
        return httpx.Response(
            200,
            json={
                "status": "ok",
                "values": [
                    {
                        "datetime": active.strftime("%Y-%m-%d %H:%M:%S"),
                        "open": "3321",
                        "high": "3322",
                        "low": "3320",
                        "close": "3321.5",
                        "volume": "0",
                    },
                    {
                        "datetime": completed.strftime("%Y-%m-%d %H:%M:%S"),
                        "open": "3318",
                        "high": "3321.5",
                        "low": "3317.5",
                        "close": "3321",
                        "volume": "10",
                    },
                ],
            },
        )

    async with httpx.AsyncClient(
        base_url="https://api.twelvedata.com", transport=httpx.MockTransport(handler)
    ) as client:
        provider = TwelveDataMarketDataProvider(
            api_key="test-key",
            timeout_seconds=1,
            quote_stale_after_seconds=15,
            client=client,
        )
        quote = await provider.get_quote("XAUUSD")
        candles = await provider.get_candles("XAUUSD", Timeframe.M5, 10)

    assert quote.value == Decimal("3321.45")
    assert quote.source_timestamp == now
    assert quote.data_mode is DataMode.LIVE
    assert [candle.timestamp for candle in candles] == [completed.replace(microsecond=0)]
    assert candles[0].volume == Decimal("10")
    assert candles[0].freshness is Freshness.HISTORICAL


@pytest.mark.asyncio
async def test_upstox_normalizes_authorized_quote_and_completed_candle() -> None:
    now = datetime.now(UTC)
    completed = now - timedelta(minutes=10)
    active = now - timedelta(minutes=1)
    instrument_key = "NSE_EQ|INE002A01018"

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v2/market-quote/quotes":
            return httpx.Response(
                200,
                json={
                    "status": "success",
                    "data": {
                        "NSE_EQ:RELIANCE": {
                            "instrument_token": instrument_key,
                            "last_price": 1432.5,
                            "last_trade_time": str(int(now.timestamp() * 1000)),
                        }
                    },
                },
            )
        return httpx.Response(
            200,
            json={
                "status": "success",
                "data": {
                    "candles": [
                        [active.isoformat(), 1433, 1434, 1432, 1432.5, 0, 0],
                        [completed.isoformat(), 1430, 1433, 1429, 1432, 5021, 0],
                    ]
                },
            },
        )

    async with httpx.AsyncClient(
        base_url="https://api.upstox.com", transport=httpx.MockTransport(handler)
    ) as client:
        provider = UpstoxMarketDataProvider(
            access_token="test-token",
            symbol_map={"RELIANCE": instrument_key},
            timeout_seconds=1,
            quote_stale_after_seconds=15,
            client=client,
        )
        quote = await provider.get_quote("RELIANCE")
        candles = await provider.get_candles("RELIANCE", Timeframe.M5, 10)

    assert quote.value == Decimal("1432.5")
    assert quote.source_timestamp == datetime.fromtimestamp(
        int(now.timestamp() * 1000) / 1000, tz=UTC
    )
    assert quote.data_mode is DataMode.LIVE
    assert [candle.timestamp for candle in candles] == [completed]
    assert candles[0].volume == Decimal("5021")


@pytest.mark.asyncio
async def test_upstox_requests_native_30_minute_history() -> None:
    from datetime import date

    requested: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requested.append(request.url.path)
        return httpx.Response(
            200,
            json={
                "status": "success",
                "data": {
                    "candles": [["2026-12-11T09:15:00+05:30", 25900, 25920, 25890, 25910, 0, 0]]
                },
            },
        )

    async with httpx.AsyncClient(
        base_url="https://api.upstox.com", transport=httpx.MockTransport(handler)
    ) as client:
        provider = UpstoxMarketDataProvider(
            access_token="test-token",
            symbol_map={"NIFTY": "NSE_INDEX|Nifty 50"},
            timeout_seconds=1,
            quote_stale_after_seconds=15,
            client=client,
        )
        candles = await provider.get_historical_candles(
            "NIFTY", Timeframe.M30, date(2026, 12, 11), date(2026, 12, 11)
        )

    assert requested == [
        "/v3/historical-candle/NSE_INDEX|Nifty 50/minutes/30/2026-12-11/2026-12-11"
    ]
    assert len(candles) == 1 and candles[0].timeframe is Timeframe.M30


@pytest.mark.asyncio
async def test_composite_rejects_unmapped_india_symbols() -> None:
    async with httpx.AsyncClient() as client:
        provider = TwelveDataUpstoxMarketDataProvider(
            twelve_data=TwelveDataMarketDataProvider(
                api_key="test-key",
                timeout_seconds=1,
                quote_stale_after_seconds=15,
                client=client,
            ),
            upstox=UpstoxMarketDataProvider(
                access_token="test-token",
                symbol_map={"RELIANCE": "NSE_EQ|INE002A01018"},
                timeout_seconds=1,
                quote_stale_after_seconds=15,
                client=client,
            ),
            india_symbols=frozenset({"RELIANCE", "NIFTY"}),
            poll_interval_seconds=1,
        )
        with pytest.raises(KeyError, match="NIFTY"):
            await provider.get_quote("NIFTY")


@pytest.mark.asyncio
async def test_upstox_rejects_wrong_instrument_even_when_only_one_returned() -> None:
    from app.providers.live import LiveProviderError

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "status": "success",
                "data": {
                    "wrong": {
                        "instrument_token": "NSE_EQ|OTHER",
                        "last_price": 10,
                        "last_trade_time": datetime.now(UTC).isoformat(),
                    }
                },
            },
        )

    async with httpx.AsyncClient(
        base_url="https://api.upstox.com", transport=httpx.MockTransport(handler)
    ) as client:
        provider = UpstoxMarketDataProvider(
            access_token="test",
            symbol_map={"RELIANCE": "NSE_EQ|EXPECTED"},
            timeout_seconds=1,
            quote_stale_after_seconds=15,
            client=client,
        )
        with pytest.raises(LiveProviderError, match="does not match"):
            await provider.get_quote("RELIANCE")


def test_future_timestamp_cannot_be_labeled_live() -> None:
    from app.providers.live import LiveProviderError, freshness_for

    with pytest.raises(LiveProviderError, match="future"):
        freshness_for(datetime.now(UTC) + timedelta(hours=1), live_threshold_seconds=15)


@pytest.mark.asyncio
@pytest.mark.parametrize("status", [401, 403, 429, 500])
async def test_vendor_errors_never_expose_response_body(status: int) -> None:
    from app.providers.live import LiveProviderError

    async with httpx.AsyncClient(
        base_url="https://api.twelvedata.com",
        transport=httpx.MockTransport(
            lambda request: httpx.Response(status, text="secret-provider-token")
        ),
    ) as client:
        provider = TwelveDataMarketDataProvider(
            api_key="secret-provider-token",
            timeout_seconds=1,
            quote_stale_after_seconds=15,
            client=client,
        )
        with pytest.raises(LiveProviderError) as caught:
            await provider.get_quote("XAUUSD")
        assert "secret-provider-token" not in str(caught.value)


def test_live_configuration_requires_credentials_and_complete_mapping() -> None:
    from pydantic import SecretStr, ValidationError

    from app.core.config import Settings
    from app.providers.factory import build_market_data_provider

    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            data_mode="live",
            live_provider_enabled=True,
            live_provider_name="twelve_upstox",
        )
    settings = Settings(
        _env_file=None,
        data_mode="live",
        live_provider_enabled=True,
        live_provider_name="twelve_upstox",
        twelve_data_api_key=SecretStr("test"),
        upstox_access_token=SecretStr("test"),
        upstox_symbol_map={"NIFTY": "NSE_INDEX|Nifty 50"},
    )
    with pytest.raises(RuntimeError, match="missing required instruments"):
        build_market_data_provider(settings)


@pytest.mark.asyncio
async def test_live_startup_refuses_demo_database(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    from dataclasses import replace

    from sqlalchemy import select

    from app.engines.data_quality import DataQualityEngine
    from app.models.instrument import Instrument
    from app.providers.demo import DemoMarketDataProvider
    from app.services.instruments import seed_instrument_registry
    from app.services.market_stream import MarketStreamService
    from app.websocket.hub import WebSocketHub

    demo = DemoMarketDataProvider()
    candle = (await demo.get_candles("XAUUSD", Timeframe.M5, 1))[0]
    async with session_factory() as session:
        await seed_instrument_registry(session)
        instrument = await session.scalar(select(Instrument).where(Instrument.symbol == "XAUUSD"))
        assert instrument is not None
        session.add(MarketStreamService._candle_model(instrument.id, candle))
        await session.commit()
    demo.descriptor = replace(demo.descriptor, is_demo=False)
    service = MarketStreamService(
        demo, session_factory, None, DataQualityEngine(0.2), WebSocketHub(), 1000
    )
    with pytest.raises(RuntimeError, match="Data mode isolation"):
        await service.initialize()


def test_cached_live_quote_ages_to_stale() -> None:
    from app.schemas.common import DataQuality, Freshness
    from app.schemas.market_data import NormalizedQuote
    from app.services.market_stream import MarketStreamService

    quote = NormalizedQuote(
        instrument="XAUUSD",
        value=Decimal("2000"),
        source="authorized",
        source_timestamp=datetime.now(UTC) - timedelta(minutes=10),
        received_at=datetime.now(UTC),
        latency_ms=1,
        freshness=Freshness.LIVE,
        quality=DataQuality.VALID,
        data_mode=DataMode.LIVE,
    )
    assert MarketStreamService._age_quote(quote).freshness is Freshness.STALE


async def test_confirmed_live_candle_revision_is_rejected(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    from sqlalchemy import select

    from app.engines.data_quality import DataQualityEngine, DataQualityError
    from app.models.instrument import Instrument
    from app.providers.demo import DemoMarketDataProvider
    from app.services.instruments import seed_instrument_registry
    from app.services.market_stream import MarketStreamService
    from app.websocket.hub import WebSocketHub

    provider = DemoMarketDataProvider()
    candle = (await provider.get_candles("XAUUSD", Timeframe.M5, 1))[0].model_copy(
        update={"data_mode": DataMode.LIVE, "source": "test_feed"}
    )
    service = MarketStreamService(
        provider, session_factory, None, DataQualityEngine(0.2), WebSocketHub(), 1000
    )
    async with session_factory() as session:
        await seed_instrument_registry(session)
        instrument = await session.scalar(select(Instrument).where(Instrument.symbol == "XAUUSD"))
        assert instrument is not None
        assert await service._upsert_candle(session, instrument.id, candle)
        await session.commit()
        assert not await service._upsert_candle(session, instrument.id, candle)
        revised = candle.model_copy(update={"close": candle.close + Decimal("1")})
        with pytest.raises(DataQualityError, match="revised"):
            await service._upsert_candle(session, instrument.id, revised)


def test_live_configuration_errors_do_not_echo_credentials() -> None:
    from pydantic import ValidationError

    from app.core.config import Settings

    secret = "private-provider-token-do-not-echo"
    with pytest.raises(ValidationError) as error:
        Settings(_env_file=None, data_mode="live", twelve_data_api_key=secret)
    assert secret not in str(error.value)
