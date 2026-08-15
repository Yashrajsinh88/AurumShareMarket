from __future__ import annotations

import asyncio
import math
from collections.abc import AsyncIterator, Mapping
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import ClassVar

from app.providers.base import (
    MarketDataProvider,
    ProviderCapability,
    ProviderDescriptor,
    ProviderResult,
)
from app.schemas.common import TIMEFRAME_SECONDS, DataMode, DataQuality, Freshness, Timeframe
from app.schemas.market_data import NormalizedCandle, NormalizedQuote, UnavailableCapability


class DemoMarketDataProvider(MarketDataProvider):
    """Deterministic historical replay; values are never represented as live market data."""

    descriptor = ProviderDescriptor(
        name="demo_replay",
        display_name="Demo Replay",
        capabilities=frozenset({ProviderCapability.QUOTES, ProviderCapability.CANDLES}),
        is_demo=True,
    )

    _base_prices: ClassVar[dict[str, Decimal]] = {
        "XAUUSD": Decimal("2387.40"),
        "NIFTY": Decimal("24652.15"),
        "BANKNIFTY": Decimal("53218.40"),
        "NIFTYIT": Decimal("42150.00"),
        "NIFTYAUTO": Decimal("23840.00"),
        "NIFTYPHARMA": Decimal("22450.00"),
        "NIFTYMETAL": Decimal("9360.00"),
        "RELIANCE": Decimal("2896.75"),
        "HDFCBANK": Decimal("1712.00"),
        "ICICIBANK": Decimal("1248.00"),
        "SBIN": Decimal("812.00"),
        "TCS": Decimal("4125.00"),
        "INFY": Decimal("1865.00"),
        "MARUTI": Decimal("12480.00"),
        "TATAMOTORS": Decimal("948.00"),
        "SUNPHARMA": Decimal("1810.00"),
        "DRREDDY": Decimal("1320.00"),
        "TATASTEEL": Decimal("158.00"),
        "HINDALCO": Decimal("672.00"),
    }
    _amplitudes: ClassVar[dict[str, Decimal]] = {
        "XAUUSD": Decimal("6.5"),
        "NIFTY": Decimal("55"),
        "BANKNIFTY": Decimal("140"),
        "NIFTYIT": Decimal("125"),
        "NIFTYAUTO": Decimal("75"),
        "NIFTYPHARMA": Decimal("68"),
        "NIFTYMETAL": Decimal("42"),
        "RELIANCE": Decimal("12"),
        "HDFCBANK": Decimal("8"),
        "ICICIBANK": Decimal("7"),
        "SBIN": Decimal("6"),
        "TCS": Decimal("18"),
        "INFY": Decimal("10"),
        "MARUTI": Decimal("42"),
        "TATAMOTORS": Decimal("6"),
        "SUNPHARMA": Decimal("8"),
        "DRREDDY": Decimal("7"),
        "TATASTEEL": Decimal("2"),
        "HINDALCO": Decimal("5"),
    }

    def __init__(self, tick_interval_seconds: float = 1.0) -> None:
        self._tick_interval_seconds = tick_interval_seconds
        self._sequence = 0
        self._replay_epoch = datetime(2025, 1, 6, 3, 45, tzinfo=UTC)

    def _ensure_symbol(self, symbol: str) -> str:
        normalized = symbol.strip().upper()
        if normalized not in self._base_prices:
            raise KeyError(f"demo replay has no fixture for {normalized}")
        return normalized

    def _price(self, symbol: str, step: int) -> Decimal:
        base = self._base_prices[symbol]
        amplitude = self._amplitudes[symbol]
        signature = sum(ord(character) for character in symbol)
        phase = signature % 31
        wave = Decimal(str(math.sin((step + phase) / 19) + 0.35 * math.sin((step + phase) / 7)))
        drift_direction = Decimal((signature % 5) - 2) / Decimal(2)
        drift = amplitude * Decimal(step % 240) / Decimal("720") * drift_direction
        return (base + (amplitude * wave) + drift).quantize(Decimal("0.01"))

    async def get_quote(self, symbol: str) -> NormalizedQuote:
        normalized = self._ensure_symbol(symbol)
        self._sequence += 1
        received_at = datetime.now(UTC)
        return NormalizedQuote(
            instrument=normalized,
            value=self._price(normalized, self._sequence),
            source=self.descriptor.name,
            source_timestamp=self._replay_epoch
            + timedelta(seconds=self._sequence * TIMEFRAME_SECONDS[Timeframe.M5]),
            received_at=received_at,
            latency_ms=1,
            freshness=Freshness.HISTORICAL,
            quality=DataQuality.VALID,
            data_mode=DataMode.DEMO,
        )

    async def get_candles(
        self, symbol: str, timeframe: Timeframe, limit: int
    ) -> list[NormalizedCandle]:
        normalized = self._ensure_symbol(symbol)
        if limit < 1 or limit > 5000:
            raise ValueError("limit must be between 1 and 5000")
        self._sequence = max(self._sequence, limit)
        seconds = TIMEFRAME_SECONDS[timeframe]
        replay_seconds = self._sequence * TIMEFRAME_SECONDS[Timeframe.M5]
        aligned_seconds = replay_seconds - (replay_seconds % seconds)
        anchor = self._replay_epoch + timedelta(seconds=aligned_seconds)
        step_width = max(1, seconds // TIMEFRAME_SECONDS[Timeframe.M5])
        received_at = datetime.now(UTC)
        candles: list[NormalizedCandle] = []
        for offset in range(limit - 1, -1, -1):
            step = self._sequence - offset * step_width
            close = self._price(normalized, step)
            open_value = self._price(normalized, max(step - 1, 0))
            amplitude = self._amplitudes[normalized]
            wick = (amplitude * Decimal("0.08") + Decimal("0.01")).quantize(Decimal("0.01"))
            high = max(open_value, close) + wick
            low = min(open_value, close) - wick
            timestamp = anchor - timedelta(seconds=offset * seconds)
            candles.append(
                NormalizedCandle(
                    instrument=normalized,
                    timeframe=timeframe,
                    timestamp=timestamp,
                    open=open_value,
                    high=high,
                    low=low,
                    close=close,
                    volume=Decimal(800 + ((step * 37) % 500)),
                    source=self.descriptor.name,
                    received_at=received_at,
                    latency_ms=1,
                    freshness=Freshness.HISTORICAL,
                    quality=DataQuality.VALID,
                    data_mode=DataMode.DEMO,
                )
            )
        return candles

    def _unavailable(self, symbol: str, capability: ProviderCapability) -> UnavailableCapability:
        normalized = self._ensure_symbol(symbol)
        return UnavailableCapability(
            instrument=normalized,
            capability=capability.value,
            source=self.descriptor.name,
            as_of=datetime.now(UTC),
            reason="Demo replay does not contain licensed flow or order-book data.",
        )

    async def get_trades(self, symbol: str, limit: int) -> ProviderResult:
        del limit
        return self._unavailable(symbol, ProviderCapability.TRADES)

    async def get_market_depth(self, symbol: str) -> ProviderResult:
        return self._unavailable(symbol, ProviderCapability.MARKET_DEPTH)

    async def get_open_interest(self, symbol: str) -> ProviderResult:
        return self._unavailable(symbol, ProviderCapability.OPEN_INTEREST)

    async def resume_from(self, latest_candles: Mapping[str, datetime]) -> None:
        """Resume after the newest persisted 5-minute replay candle."""
        if not latest_candles:
            return
        latest = max(latest_candles.values())
        normalized = latest if latest.tzinfo is not None else latest.replace(tzinfo=UTC)
        elapsed_seconds = max(
            0,
            int((normalized.astimezone(UTC) - self._replay_epoch).total_seconds()),
        )
        self._sequence = max(self._sequence, elapsed_seconds // TIMEFRAME_SECONDS[Timeframe.M5])

    async def stream_symbols(
        self, symbols: list[str]
    ) -> AsyncIterator[tuple[NormalizedQuote, NormalizedCandle]]:
        while True:
            for symbol in symbols:
                quote = await self.get_quote(symbol)
                candle = (await self.get_candles(symbol, Timeframe.M5, 1))[0]
                yield quote, candle
            await asyncio.sleep(self._tick_interval_seconds)
