from __future__ import annotations

import time
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

import httpx

from app.providers.base import (
    MarketDataProvider,
    ProviderCapability,
    ProviderDescriptor,
    ProviderResult,
)
from app.providers.live import (
    LIVE_QUALITY,
    LiveProviderError,
    freshness_for,
    parse_provider_timestamp,
    require_decimal,
    require_list,
    require_mapping,
)
from app.schemas.common import DataMode, Freshness, Timeframe
from app.schemas.market_data import NormalizedCandle, NormalizedQuote, UnavailableCapability

_TIMEFRAME_INTERVALS: dict[Timeframe, str] = {
    Timeframe.M5: "5min",
    Timeframe.M15: "15min",
    Timeframe.M30: "30min",
    Timeframe.H1: "1h",
    Timeframe.H4: "4h",
    Timeframe.D1: "1day",
    Timeframe.W1: "1week",
}


class TwelveDataMarketDataProvider(MarketDataProvider):
    """Authorized Twelve Data adapter for the licensed XAU/USD feed.

    Quotes use the provider timestamp when supplied. Candles exclude the active bar so
    deterministic market-structure levels are calculated from confirmed OHLC observations only.
    """

    descriptor = ProviderDescriptor(
        name="twelve_data",
        display_name="Twelve Data",
        capabilities=frozenset({ProviderCapability.QUOTES, ProviderCapability.CANDLES}),
        is_demo=False,
    )

    def __init__(
        self,
        *,
        api_key: str,
        timeout_seconds: float,
        quote_stale_after_seconds: int,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        if not api_key.strip():
            raise ValueError("Twelve Data API key must not be empty")
        self._api_key = api_key
        self._timeout_seconds = timeout_seconds
        self._quote_stale_after_seconds = quote_stale_after_seconds
        self._client = client

    @staticmethod
    def supports(symbol: str) -> bool:
        return symbol.strip().upper() == "XAUUSD"

    @staticmethod
    def _provider_symbol(symbol: str) -> str:
        normalized = symbol.strip().upper()
        if normalized != "XAUUSD":
            raise KeyError(f"Twelve Data is not configured for {normalized}")
        return "XAU/USD"

    async def _get_json(self, path: str, params: dict[str, str]) -> tuple[dict[str, Any], int]:
        started = time.perf_counter()
        headers = {"Authorization": f"apikey {self._api_key}", "Accept": "application/json"}
        try:
            if self._client is None:
                async with httpx.AsyncClient(
                    base_url="https://api.twelvedata.com",
                    timeout=self._timeout_seconds,
                ) as client:
                    response = await client.get(path, params=params, headers=headers)
            else:
                response = await self._client.get(path, params=params, headers=headers)
        except httpx.HTTPError as exc:
            raise LiveProviderError("Twelve Data request failed") from exc
        latency_ms = round((time.perf_counter() - started) * 1000)
        if response.status_code != httpx.codes.OK:
            raise LiveProviderError(f"Twelve Data request failed with HTTP {response.status_code}")
        try:
            payload = require_mapping(response.json(), context="Twelve Data")
        except ValueError as exc:
            raise LiveProviderError("Twelve Data returned invalid JSON") from exc
        if str(payload.get("status", "ok")).lower() == "error":
            raise LiveProviderError("Twelve Data rejected the requested market-data query")
        return payload, latency_ms

    async def get_quote(self, symbol: str) -> NormalizedQuote:
        provider_symbol = self._provider_symbol(symbol)
        payload, latency_ms = await self._get_json("/quote", {"symbol": provider_symbol})
        value = require_decimal(
            payload.get("close", payload.get("price")), context="Twelve Data quote"
        )
        source_timestamp = parse_provider_timestamp(
            payload.get("timestamp"), context="Twelve Data quote"
        )
        received_at = datetime.now(UTC)
        return NormalizedQuote(
            instrument=symbol,
            value=value,
            source=self.descriptor.name,
            source_timestamp=source_timestamp,
            received_at=received_at,
            latency_ms=latency_ms,
            freshness=freshness_for(
                source_timestamp, live_threshold_seconds=self._quote_stale_after_seconds
            ),
            quality=LIVE_QUALITY,
            data_mode=DataMode.LIVE,
        )

    async def get_candles(
        self, symbol: str, timeframe: Timeframe, limit: int
    ) -> list[NormalizedCandle]:
        if limit < 1 or limit > 5000:
            raise ValueError("limit must be between 1 and 5000")
        provider_symbol = self._provider_symbol(symbol)
        payload, latency_ms = await self._get_json(
            "/time_series",
            {
                "symbol": provider_symbol,
                "interval": _TIMEFRAME_INTERVALS[timeframe],
                "timezone": "UTC",
                "outputsize": str(min(limit + 2, 5000)),
            },
        )
        values = require_list(payload.get("values"), context="Twelve Data time series")
        received_at = datetime.now(UTC)
        candles: list[NormalizedCandle] = []
        for value in values:
            row = require_mapping(value, context="Twelve Data candle")
            timestamp = parse_provider_timestamp(row.get("datetime"), context="Twelve Data candle")
            if timestamp.timestamp() + _timeframe_seconds(timeframe) > received_at.timestamp():
                continue
            candles.append(
                NormalizedCandle(
                    instrument=symbol,
                    timeframe=timeframe,
                    timestamp=timestamp,
                    open=require_decimal(row.get("open"), context="Twelve Data candle open"),
                    high=require_decimal(row.get("high"), context="Twelve Data candle high"),
                    low=require_decimal(row.get("low"), context="Twelve Data candle low"),
                    close=require_decimal(row.get("close"), context="Twelve Data candle close"),
                    volume=_parse_volume(row.get("volume")),
                    source=self.descriptor.name,
                    received_at=received_at,
                    latency_ms=latency_ms,
                    freshness=Freshness.HISTORICAL,
                    quality=LIVE_QUALITY,
                    data_mode=DataMode.LIVE,
                )
            )
        ordered = sorted(candles, key=lambda candle: candle.timestamp)
        if not ordered:
            raise LiveProviderError("Twelve Data returned no completed candles")
        return ordered[-limit:]

    async def get_trades(self, symbol: str, limit: int) -> ProviderResult:
        del limit
        return self._unavailable(symbol, ProviderCapability.TRADES)

    async def get_market_depth(self, symbol: str) -> ProviderResult:
        return self._unavailable(symbol, ProviderCapability.MARKET_DEPTH)

    async def get_open_interest(self, symbol: str) -> ProviderResult:
        return self._unavailable(symbol, ProviderCapability.OPEN_INTEREST)

    def _unavailable(self, symbol: str, capability: ProviderCapability) -> UnavailableCapability:
        self._provider_symbol(symbol)
        return UnavailableCapability(
            instrument=symbol,
            capability=capability.value,
            source=self.descriptor.name,
            as_of=datetime.now(UTC),
            reason="The configured XAU/USD feed does not carry this licensed capability.",
        )


def _timeframe_seconds(timeframe: Timeframe) -> int:
    return {
        Timeframe.M5: 300,
        Timeframe.M15: 900,
        Timeframe.M30: 1800,
        Timeframe.H1: 3600,
        Timeframe.H4: 14_400,
        Timeframe.D1: 86_400,
        Timeframe.W1: 604_800,
    }[timeframe]


def _parse_volume(value: object) -> Decimal | None:
    if value is None:
        return None
    try:
        decimal = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise LiveProviderError(
            "Twelve Data candle volume contains an invalid numeric value"
        ) from exc
    if not decimal.is_finite() or decimal < 0:
        raise LiveProviderError("Twelve Data candle volume cannot be negative")
    return decimal
