from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

import httpx
import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models.options import OptionChainCapture, OptionQuoteSnapshot
from app.providers.upstox import UpstoxMarketDataProvider
from app.services.option_capture import OptionChainRecorder

IST = ZoneInfo("Asia/Kolkata")
NOW = datetime(2026, 12, 14, 10, 0, tzinfo=IST)
KEY = "NSE_INDEX|Nifty 50"


def chain(*, underlying: str = KEY, crossed_put: bool = False) -> dict[str, object]:
    return {
        "status": "success",
        "data": [
            {
                "expiry": "2026-12-15",
                "underlying_key": underlying,
                "underlying_spot_price": 25921.8,
                "strike_price": 25900,
                "call_options": {
                    "instrument_key": "NSE_FO|CE1",
                    "market_data": {
                        "bid_price": 243.5,
                        "ask_price": 244,
                        "bid_qty": 65,
                        "ask_qty": 130,
                        "ltp": 243.8,
                        "volume": 1000,
                        "oi": 4000,
                    },
                    "option_greeks": {"delta": 0.51, "iv": 14.2},
                },
                "put_options": {
                    "instrument_key": "NSE_FO|PE1",
                    "market_data": {
                        "bid_price": 265 if crossed_put else 240,
                        "ask_price": 241,
                        "bid_qty": 65,
                        "ask_qty": 65,
                        "ltp": 240.5,
                        "volume": 800,
                        "oi": 3000,
                    },
                    "option_greeks": {"delta": -0.49, "iv": 14.5},
                },
            }
        ],
    }


def provider(
    payload: dict[str, object], calls: list[str], *, market_open: bool = True
) -> UpstoxMarketDataProvider:
    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.path)
        if request.url.path == "/v2/market/status/NFO":
            return httpx.Response(
                200,
                json={
                    "status": "success",
                    "data": {
                        "exchange": "NFO",
                        "status": "NORMAL_OPEN" if market_open else "NORMAL_CLOSE",
                    },
                },
            )
        if request.url.path == "/v2/option/contract":
            return httpx.Response(200, json={"data": [{"expiry": "2026-12-15"}]})
        if request.url.path == "/v2/option/chain":
            assert request.url.params["instrument_key"] == KEY
            assert request.url.params["expiry_date"] == "2026-12-15"
            return httpx.Response(200, json=payload)
        raise AssertionError("Unexpected vendor request")

    client = httpx.AsyncClient(
        base_url="https://api.upstox.com", transport=httpx.MockTransport(handler)
    )
    result = UpstoxMarketDataProvider(
        access_token="test-token",
        symbol_map={"NIFTY": KEY},
        timeout_seconds=2,
        quote_stale_after_seconds=15,
        client=client,
    )
    return result


@pytest.mark.asyncio
async def test_capture_saves_valid_observed_quotes(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    calls: list[str] = []
    adapter = provider(chain(crossed_put=True), calls)
    result = await OptionChainRecorder(session_factory, adapter).capture(NOW)
    assert result["status"] == "captured"
    assert result["contracts_saved"] == 1
    assert result["contracts_skipped"] == 1
    assert calls == ["/v2/market/status/NFO", "/v2/option/contract", "/v2/option/chain"]
    async with session_factory() as session:
        capture = await session.scalar(select(OptionChainCapture))
        quote = await session.scalar(select(OptionQuoteSnapshot))
    assert capture is not None and quote is not None
    assert capture.quote_time_status == "UNVERIFIED"
    assert quote.bid == Decimal("243.5")
    assert quote.side == "CE"
    assert quote.capture_id == capture.id
    await adapter._client.aclose()  # type: ignore[union-attr]


@pytest.mark.asyncio
async def test_weekend_does_not_call_broker_or_write(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    calls: list[str] = []
    adapter = provider(chain(), calls)
    result = await OptionChainRecorder(session_factory, adapter).capture(
        datetime(2026, 12, 12, 10, 0, tzinfo=IST)
    )
    assert result == {"status": "skipped", "reason": "outside_research_session"}
    assert calls == []
    async with session_factory() as session:
        assert await session.scalar(select(func.count(OptionChainCapture.id))) == 0
    await adapter._client.aclose()  # type: ignore[union-attr]


@pytest.mark.asyncio
async def test_wrong_underlying_never_persists(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    calls: list[str] = []
    adapter = provider(chain(underlying="NSE_INDEX|Nifty Bank"), calls)
    with pytest.raises(ValueError, match="does not match"):
        await OptionChainRecorder(session_factory, adapter).capture(NOW)
    async with session_factory() as session:
        assert await session.scalar(select(func.count(OptionChainCapture.id))) == 0
    await adapter._client.aclose()  # type: ignore[union-attr]


@pytest.mark.asyncio
async def test_closed_exchange_does_not_fetch_chain(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    calls: list[str] = []
    adapter = provider(chain(), calls, market_open=False)
    result = await OptionChainRecorder(session_factory, adapter).capture(NOW)
    assert result == {"status": "skipped", "reason": "nse_fo_closed"}
    assert calls == ["/v2/market/status/NFO"]
    await adapter._client.aclose()  # type: ignore[union-attr]


@pytest.mark.asyncio
async def test_put_delta_is_saved_as_negative(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    calls: list[str] = []
    adapter = provider(chain(), calls)
    result = await OptionChainRecorder(session_factory, adapter).capture(NOW)
    assert result["contracts_saved"] == 2
    async with session_factory() as session:
        put = await session.scalar(
            select(OptionQuoteSnapshot).where(OptionQuoteSnapshot.side == "PE")
        )
    assert put is not None and put.delta == Decimal("-0.49")
    await adapter._client.aclose()  # type: ignore[union-attr]
