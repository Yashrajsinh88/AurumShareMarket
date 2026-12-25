from __future__ import annotations

import time
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import TypeVar

import structlog

from app.observability.metrics import MetricsRegistry
from app.providers.base import (
    MarketDataProvider,
    ProviderCapability,
    ProviderDescriptor,
    ProviderResult,
)
from app.schemas.common import Timeframe
from app.schemas.market_data import NormalizedCandle, NormalizedQuote

logger = structlog.get_logger(__name__)
ResultT = TypeVar("ResultT")


@dataclass(slots=True)
class _Circuit:
    failures: int = 0
    opened_until: float = 0.0


class ResilientMarketDataProvider(MarketDataProvider):
    """Capability-aware failover that never crosses the demo/live trust boundary."""

    def __init__(
        self,
        providers: list[MarketDataProvider],
        *,
        failure_threshold: int,
        recovery_seconds: float,
        metrics: MetricsRegistry | None = None,
    ) -> None:
        if not providers:
            raise ValueError("at least one market-data provider is required")
        modes = {provider.descriptor.is_demo for provider in providers}
        if len(modes) != 1:
            raise ValueError("live providers and demo replay cannot share a failover pool")
        names = [provider.descriptor.name for provider in providers]
        if len(names) != len(set(names)):
            raise ValueError("provider names must be unique within a failover pool")
        self._providers = tuple(providers)
        self._failure_threshold = failure_threshold
        self._recovery_seconds = recovery_seconds
        self._metrics = metrics
        self._active_index = 0
        self._circuits = [_Circuit() for _ in providers]
        self._failover_count = 0
        self.descriptor: ProviderDescriptor = self._providers[0].descriptor

    def supports(self, symbol: str) -> bool:
        return any(provider.supports(symbol) for provider in self._providers)

    @property
    def state(self) -> dict[str, object]:
        now = time.monotonic()
        return {
            "active_provider": self.descriptor.name,
            "failover_count": self._failover_count,
            "providers": [
                {
                    "name": provider.descriptor.name,
                    "failures": circuit.failures,
                    "circuit": "OPEN" if circuit.opened_until > now else "CLOSED",
                }
                for provider, circuit in zip(self._providers, self._circuits, strict=True)
            ],
        }

    async def get_quote(self, symbol: str) -> NormalizedQuote:
        return await self._call(
            ProviderCapability.QUOTES,
            lambda provider: provider.get_quote(symbol),
        )

    async def get_candles(
        self, symbol: str, timeframe: Timeframe, limit: int
    ) -> list[NormalizedCandle]:
        return await self._call(
            ProviderCapability.CANDLES,
            lambda provider: provider.get_candles(symbol, timeframe, limit),
        )

    async def get_trades(self, symbol: str, limit: int) -> ProviderResult:
        return await self._call(
            ProviderCapability.TRADES,
            lambda provider: provider.get_trades(symbol, limit),
        )

    async def get_market_depth(self, symbol: str) -> ProviderResult:
        return await self._call(
            ProviderCapability.MARKET_DEPTH,
            lambda provider: provider.get_market_depth(symbol),
        )

    async def get_open_interest(self, symbol: str) -> ProviderResult:
        return await self._call(
            ProviderCapability.OPEN_INTEREST,
            lambda provider: provider.get_open_interest(symbol),
        )

    async def resume_from(self, latest_candles: Mapping[str, datetime]) -> None:
        successful = False
        last_error: Exception | None = None
        for index in self._ordered_indexes(None):
            try:
                await self._providers[index].resume_from(latest_candles)
                self._record_success(index, "resume")
                successful = True
            except Exception as exc:
                last_error = exc
                await self._record_failure(index, "resume", exc)
        if not successful and last_error is not None:
            raise RuntimeError("all market-data providers failed to resume") from last_error

    async def stream_symbols(
        self, symbols: list[str]
    ) -> AsyncIterator[tuple[NormalizedQuote, NormalizedCandle]]:
        last_error: Exception | None = None
        for index in self._ordered_indexes(ProviderCapability.QUOTES):
            provider = self._providers[index]
            try:
                async for observation in provider.stream_symbols(symbols):
                    self._record_success(index, "stream")
                    yield observation
                raise RuntimeError("provider stream ended unexpectedly")
            except Exception as exc:
                last_error = exc
                await self._record_failure(index, "stream", exc)
        raise RuntimeError("all market-data provider streams are unavailable") from last_error

    async def _call(
        self,
        capability: ProviderCapability,
        operation: Callable[[MarketDataProvider], Awaitable[ResultT]],
    ) -> ResultT:
        last_error: Exception | None = None
        attempted = False
        for index in self._ordered_indexes(capability):
            attempted = True
            try:
                result = await operation(self._providers[index])
                self._record_success(index, capability.value)
                return result
            except KeyError:
                raise
            except Exception as exc:
                last_error = exc
                await self._record_failure(index, capability.value, exc)
        if not attempted:
            raise RuntimeError(f"no configured provider supports {capability.value}")
        raise RuntimeError(f"all providers failed for {capability.value}") from last_error

    def _ordered_indexes(self, capability: ProviderCapability | None) -> list[int]:
        now = time.monotonic()
        order = [self._active_index] + [
            index for index in range(len(self._providers)) if index != self._active_index
        ]
        return [
            index
            for index in order
            if self._circuits[index].opened_until <= now
            and (capability is None or capability in self._providers[index].descriptor.capabilities)
        ]

    def _record_success(self, index: int, capability: str) -> None:
        circuit = self._circuits[index]
        circuit.failures = 0
        circuit.opened_until = 0.0
        if index == self._active_index:
            return
        previous = self.descriptor.name
        self._active_index = index
        self.descriptor = self._providers[index].descriptor
        self._failover_count += 1
        if self._metrics is not None:
            self._metrics.record_provider_failover(capability)
        logger.info(
            "market_provider_failover",
            previous_provider=previous,
            active_provider=self.descriptor.name,
            capability=capability,
        )

    async def _record_failure(self, index: int, capability: str, exc: Exception) -> None:
        circuit = self._circuits[index]
        circuit.failures += 1
        if circuit.failures >= self._failure_threshold:
            circuit.opened_until = time.monotonic() + self._recovery_seconds
        await logger.awarning(
            "market_provider_failure",
            provider=self._providers[index].descriptor.name,
            capability=capability,
            failure_count=circuit.failures,
            circuit="OPEN" if circuit.opened_until > time.monotonic() else "CLOSED",
            error_type=type(exc).__name__,
        )
