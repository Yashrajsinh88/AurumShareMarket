from __future__ import annotations

import asyncio
import time
from collections.abc import AsyncIterator, Mapping
from datetime import datetime

from app.providers.base import (
    MarketDataProvider,
    ProviderCapability,
    ProviderDescriptor,
    ProviderResult,
)
from app.providers.twelve_data import TwelveDataMarketDataProvider
from app.providers.upstox import UpstoxMarketDataProvider
from app.schemas.common import TIMEFRAME_SECONDS, Timeframe
from app.schemas.market_data import NormalizedCandle, NormalizedQuote


class TwelveDataUpstoxMarketDataProvider(MarketDataProvider):
    """Routes Gold and NSE symbols to their separately authorized providers.

    This is one live trust boundary: no call can fall back to a demo provider, and every
    configured application symbol must resolve to exactly one upstream source.
    """

    descriptor = ProviderDescriptor(
        name="twelve_upstox",
        display_name="Twelve Data + Upstox",
        capabilities=frozenset({ProviderCapability.QUOTES, ProviderCapability.CANDLES}),
        is_demo=False,
    )

    def __init__(
        self,
        *,
        twelve_data: TwelveDataMarketDataProvider | None,
        upstox: UpstoxMarketDataProvider,
        india_symbols: frozenset[str],
        poll_interval_seconds: float,
    ) -> None:
        if poll_interval_seconds <= 0:
            raise ValueError("live polling interval must be positive")
        if twelve_data is None:
            self.descriptor = upstox.descriptor
        self._twelve_data = twelve_data
        self._upstox = upstox
        self._india_symbols = frozenset(symbol.upper() for symbol in india_symbols)
        self._poll_interval_seconds = poll_interval_seconds

    def supports(self, symbol: str) -> bool:
        normalized = symbol.strip().upper()
        return (normalized == "XAUUSD" and self._twelve_data is not None) or (
            normalized in self._india_symbols and self._upstox.supports(normalized)
        )

    def _provider_for(self, symbol: str) -> MarketDataProvider:
        normalized = symbol.strip().upper()
        if normalized == "XAUUSD":
            if self._twelve_data is None:
                raise RuntimeError("Gold provider is not configured")
            return self._twelve_data
        if normalized in self._india_symbols and self._upstox.supports(normalized):
            return self._upstox
        raise KeyError(f"No authorized live provider is configured for {normalized}")

    async def get_quote(self, symbol: str) -> NormalizedQuote:
        return await self._provider_for(symbol).get_quote(symbol)

    async def get_candles(
        self, symbol: str, timeframe: Timeframe, limit: int
    ) -> list[NormalizedCandle]:
        return await self._provider_for(symbol).get_candles(symbol, timeframe, limit)

    async def get_trades(self, symbol: str, limit: int) -> ProviderResult:
        return await self._provider_for(symbol).get_trades(symbol, limit)

    async def get_market_depth(self, symbol: str) -> ProviderResult:
        return await self._provider_for(symbol).get_market_depth(symbol)

    async def get_open_interest(self, symbol: str) -> ProviderResult:
        return await self._provider_for(symbol).get_open_interest(symbol)

    async def resume_from(self, latest_candles: Mapping[str, datetime]) -> None:
        if self._twelve_data is not None:
            await self._twelve_data.resume_from(latest_candles)
        await self._upstox.resume_from(latest_candles)

    async def stream_symbols(
        self, symbols: list[str]
    ) -> AsyncIterator[tuple[NormalizedQuote, NormalizedCandle]]:
        for symbol in symbols:
            self._provider_for(symbol)
        due: dict[tuple[str, Timeframe], float] = {}
        latest: dict[tuple[str, Timeframe], datetime] = {}
        last_m5: dict[str, NormalizedCandle] = {}
        while True:
            for symbol in symbols:
                quote = await self.get_quote(symbol)
                if symbol in last_m5:
                    yield quote, last_m5[symbol]
                for timeframe in Timeframe:
                    key = (symbol, timeframe)
                    if time.monotonic() < due.get(key, 0):
                        continue
                    candles = await self.get_candles(symbol, timeframe, 240)
                    if timeframe is Timeframe.M5:
                        last_m5[symbol] = candles[-1]
                    for candle in candles:
                        if key not in latest or candle.timestamp > latest[key]:
                            yield quote, candle
                            latest[key] = candle.timestamp
                    due[key] = time.monotonic() + min(TIMEFRAME_SECONDS[timeframe], 900)
            await asyncio.sleep(self._poll_interval_seconds)
