from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import AsyncIterator, Mapping
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from app.schemas.common import Timeframe
from app.schemas.market_data import NormalizedCandle, NormalizedQuote, UnavailableCapability


class ProviderCapability(StrEnum):
    QUOTES = "quotes"
    CANDLES = "candles"
    TRADES = "trades"
    MARKET_DEPTH = "market_depth"
    OPEN_INTEREST = "open_interest"


@dataclass(frozen=True, slots=True)
class ProviderDescriptor:
    name: str
    display_name: str
    capabilities: frozenset[ProviderCapability]
    is_demo: bool


type ProviderResult = list[dict[str, object]] | UnavailableCapability


class MarketDataProvider(ABC):
    descriptor: ProviderDescriptor

    def supports(self, symbol: str) -> bool:
        return True

    @abstractmethod
    async def get_quote(self, symbol: str) -> NormalizedQuote:
        raise NotImplementedError

    @abstractmethod
    async def get_candles(
        self, symbol: str, timeframe: Timeframe, limit: int
    ) -> list[NormalizedCandle]:
        raise NotImplementedError

    @abstractmethod
    async def get_trades(self, symbol: str, limit: int) -> ProviderResult:
        raise NotImplementedError

    @abstractmethod
    async def get_market_depth(self, symbol: str) -> ProviderResult:
        raise NotImplementedError

    @abstractmethod
    async def get_open_interest(self, symbol: str) -> ProviderResult:
        raise NotImplementedError

    async def stream_symbols(
        self, symbols: list[str]
    ) -> AsyncIterator[tuple[NormalizedQuote, NormalizedCandle]]:
        if False:  # pragma: no cover - makes this an optional async generator contract
            yield (
                await self.get_quote(symbols[0]),
                (await self.get_candles(symbols[0], Timeframe.M5, 1))[0],
            )
        raise NotImplementedError("provider does not implement streaming")

    async def resume_from(self, latest_candles: Mapping[str, datetime]) -> None:
        """Align a replay provider with persisted cursors before streaming.

        Live providers generally have no local cursor, so the default is a no-op.
        """
        del latest_candles
