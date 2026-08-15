from datetime import UTC, datetime, timedelta

import pytest

from app.providers.demo import DemoMarketDataProvider
from app.schemas.common import DataMode, Freshness, Timeframe
from app.schemas.market_data import UnavailableCapability


@pytest.mark.asyncio
async def test_demo_provider_is_normalized_and_never_live() -> None:
    provider = DemoMarketDataProvider(0.25)
    quote = await provider.get_quote("xauusd")
    candles = await provider.get_candles("XAUUSD", Timeframe.M5, 20)
    assert quote.instrument == "XAUUSD"
    assert quote.data_mode is DataMode.DEMO
    assert quote.freshness is Freshness.HISTORICAL
    assert all(candle.freshness is Freshness.HISTORICAL for candle in candles)
    assert [candle.timestamp for candle in candles] == sorted(
        candle.timestamp for candle in candles
    )


@pytest.mark.asyncio
async def test_unlicensed_capabilities_are_explicitly_unavailable() -> None:
    provider = DemoMarketDataProvider()
    result = await provider.get_market_depth("XAUUSD")
    assert isinstance(result, UnavailableCapability)
    assert result.freshness is Freshness.UNAVAILABLE
    assert "licensed" in result.reason


@pytest.mark.asyncio
async def test_unknown_instrument_does_not_receive_substitute_data() -> None:
    provider = DemoMarketDataProvider()
    with pytest.raises(KeyError, match="BTCUSD"):
        await provider.get_quote("BTCUSD")


@pytest.mark.asyncio
async def test_replay_resumes_after_persisted_candle() -> None:
    provider = DemoMarketDataProvider()
    latest = datetime(2025, 1, 6, 3, 45, tzinfo=UTC) + timedelta(minutes=5 * 240)
    await provider.resume_from({"XAUUSD": latest})

    stream = provider.stream_symbols(["XAUUSD"])
    _, candle = await anext(stream)

    assert candle.timestamp > latest
