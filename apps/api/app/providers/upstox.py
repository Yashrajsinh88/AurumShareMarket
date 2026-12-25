from __future__ import annotations

import time
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any
from urllib.parse import quote as urlquote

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

_TIMEFRAME_REQUESTS: dict[Timeframe, tuple[str, str]] = {
    Timeframe.M5: ("minutes", "5"),
    Timeframe.M15: ("minutes", "15"),
    Timeframe.M30: ("minutes", "30"),
    Timeframe.H1: ("hours", "1"),
    Timeframe.H4: ("hours", "4"),
    Timeframe.D1: ("days", "1"),
    Timeframe.W1: ("weeks", "1"),
}

_TIMEFRAME_SECONDS: dict[Timeframe, int] = {
    Timeframe.M5: 300,
    Timeframe.M15: 900,
    Timeframe.M30: 1800,
    Timeframe.H1: 3600,
    Timeframe.H4: 14_400,
    Timeframe.D1: 86_400,
    Timeframe.W1: 604_800,
}


class UpstoxMarketDataProvider(MarketDataProvider):
    """Authorized Upstox REST adapter for configured NSE instruments.

    Instrument keys deliberately come from deployment configuration instead of code. The
    provider rejects missing mappings, preventing a ticker rename or expired identifier from
    quietly being associated with another security.
    """

    descriptor = ProviderDescriptor(
        name="upstox",
        display_name="Upstox",
        capabilities=frozenset({ProviderCapability.QUOTES, ProviderCapability.CANDLES}),
        is_demo=False,
    )

    def __init__(
        self,
        *,
        access_token: str,
        symbol_map: dict[str, str],
        timeout_seconds: float,
        quote_stale_after_seconds: int,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        if not access_token.strip():
            raise ValueError("Upstox access token must not be empty")
        cleaned = {
            symbol.strip().upper(): instrument_key.strip()
            for symbol, instrument_key in symbol_map.items()
            if symbol.strip() and instrument_key.strip()
        }
        if not cleaned:
            raise ValueError("Upstox symbol map must not be empty")
        if len(set(cleaned.values())) != len(cleaned):
            raise ValueError("Upstox instrument keys must be unique per symbol")
        self._access_token = access_token
        self._symbol_map = cleaned
        self._timeout_seconds = timeout_seconds
        self._quote_stale_after_seconds = quote_stale_after_seconds
        self._client = client

    def supports(self, symbol: str) -> bool:
        return symbol.strip().upper() in self._symbol_map

    def _instrument_key(self, symbol: str) -> str:
        normalized = symbol.strip().upper()
        instrument_key = self._symbol_map.get(normalized)
        if instrument_key is None:
            raise KeyError(f"Upstox is not configured for {normalized}")
        return instrument_key

    def configured_instrument_key(self, symbol: str) -> str:
        return self._instrument_key(symbol)

    async def _get_json(
        self, path: str, params: dict[str, str] | None = None
    ) -> tuple[dict[str, Any], int]:
        started = time.perf_counter()
        headers = {
            "Authorization": f"Bearer {self._access_token}",
            "Accept": "application/json",
        }
        try:
            if self._client is None:
                async with httpx.AsyncClient(
                    base_url="https://api.upstox.com",
                    timeout=self._timeout_seconds,
                ) as client:
                    response = await client.get(path, params=params, headers=headers)
            else:
                response = await self._client.get(path, params=params, headers=headers)
        except httpx.HTTPError as exc:
            raise LiveProviderError("Upstox request failed") from exc
        latency_ms = round((time.perf_counter() - started) * 1000)
        if response.status_code != httpx.codes.OK:
            raise LiveProviderError(f"Upstox request failed with HTTP {response.status_code}")
        try:
            payload = require_mapping(response.json(), context="Upstox")
        except ValueError as exc:
            raise LiveProviderError("Upstox returned invalid JSON") from exc
        if str(payload.get("status", "success")).lower() != "success":
            raise LiveProviderError("Upstox rejected the requested market-data query")
        return payload, latency_ms

    async def get_quote(self, symbol: str) -> NormalizedQuote:
        instrument_key = self._instrument_key(symbol)
        payload, latency_ms = await self._get_json(
            "/v2/market-quote/quotes", {"instrument_key": instrument_key}
        )
        data = require_mapping(payload.get("data"), context="Upstox full quote")
        quote = self._quote_record(data, instrument_key)
        source_timestamp = parse_provider_timestamp(
            quote.get("last_trade_time") or quote.get("timestamp"), context="Upstox full quote"
        )
        received_at = datetime.now(UTC)
        return NormalizedQuote(
            instrument=symbol,
            value=require_decimal(quote.get("last_price"), context="Upstox last price"),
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
        instrument_key = self._instrument_key(symbol)
        encoded_key = urlquote(instrument_key, safe="")
        unit, interval = _TIMEFRAME_REQUESTS[timeframe]
        now = datetime.now(UTC)
        from_date = (now - _history_window(timeframe, limit)).date().isoformat()
        to_date = now.date().isoformat()
        payload, latency_ms = await self._get_json(
            f"/v3/historical-candle/{encoded_key}/{unit}/{interval}/{to_date}/{from_date}"
        )
        data = require_mapping(payload.get("data"), context="Upstox candle")
        rows = require_list(data.get("candles"), context="Upstox candle")
        if unit in {"minutes", "hours", "days"}:
            intraday, intraday_latency = await self._get_json(
                f"/v3/historical-candle/intraday/{encoded_key}/{unit}/{interval}"
            )
            rows += require_list(
                require_mapping(intraday.get("data"), context="Upstox intraday").get("candles"),
                context="Upstox intraday",
            )
            latency_ms += intraday_latency
        return self._normalize_candles(symbol, timeframe, rows, latency_ms)[-limit:]

    async def get_historical_candles(
        self, symbol: str, timeframe: Timeframe, from_date: date, to_date: date
    ) -> list[NormalizedCandle]:
        """Fetch one vendor-sized historical window for research/backfills."""
        if from_date > to_date:
            raise ValueError("from_date must not be after to_date")
        if timeframe in {Timeframe.M5, Timeframe.M15} and (to_date - from_date).days > 27:
            raise ValueError("minute history window must be at most 28 calendar days")
        instrument_key = self._instrument_key(symbol)
        unit, interval = _TIMEFRAME_REQUESTS[timeframe]
        payload, latency_ms = await self._get_json(
            f"/v3/historical-candle/{urlquote(instrument_key, safe='')}/{unit}/{interval}/"
            f"{to_date.isoformat()}/{from_date.isoformat()}"
        )
        rows = require_list(
            require_mapping(payload.get("data"), context="Upstox candle").get("candles"),
            context="Upstox candle",
        )
        return self._normalize_candles(symbol, timeframe, rows, latency_ms)

    def _normalize_candles(
        self, symbol: str, timeframe: Timeframe, rows: list[Any], latency_ms: int
    ) -> list[NormalizedCandle]:
        received_at = datetime.now(UTC)
        candles: list[NormalizedCandle] = []
        for row in rows:
            values = require_list(row, context="Upstox candle row")
            if len(values) < 6:
                raise LiveProviderError("Upstox candle row is incomplete")
            timestamp = parse_provider_timestamp(values[0], context="Upstox candle")
            if timestamp + timedelta(seconds=_TIMEFRAME_SECONDS[timeframe]) > received_at:
                continue
            candles.append(
                NormalizedCandle(
                    instrument=symbol,
                    timeframe=timeframe,
                    timestamp=timestamp,
                    open=require_decimal(values[1], context="Upstox candle open"),
                    high=require_decimal(values[2], context="Upstox candle high"),
                    low=require_decimal(values[3], context="Upstox candle low"),
                    close=require_decimal(values[4], context="Upstox candle close"),
                    volume=_non_negative_decimal(values[5], context="Upstox candle volume"),
                    source=self.descriptor.name,
                    received_at=received_at,
                    latency_ms=latency_ms,
                    freshness=Freshness.HISTORICAL,
                    quality=LIVE_QUALITY,
                    data_mode=DataMode.LIVE,
                )
            )
        ordered = sorted(
            {c.timestamp: c for c in candles}.values(), key=lambda candle: candle.timestamp
        )
        return ordered

    async def get_option_contracts(self) -> list[Any]:
        payload, _ = await self._get_json(
            "/v2/option/contract", {"instrument_key": self._instrument_key("NIFTY")}
        )
        return require_list(payload.get("data"), context="Upstox option contracts")

    async def get_nifty_minutes(self) -> list[dict[str, str]]:
        key = urlquote(self._instrument_key("NIFTY"), safe="")
        payload, _ = await self._get_json(f"/v3/historical-candle/intraday/{key}/minutes/1")
        rows = require_list(
            require_mapping(payload.get("data"), context="minutes").get("candles"),
            context="minutes",
        )
        now = datetime.now(UTC)
        result = []
        for row in rows:
            values = require_list(row, context="minute")
            if len(values) < 5:
                raise LiveProviderError("Incomplete minute")
            stamp = parse_provider_timestamp(values[0], context="minute")
            if stamp + timedelta(minutes=1) <= now:
                result.append(
                    dict(
                        timestamp=stamp.isoformat(),
                        open=str(require_decimal(values[1], context="open")),
                        high=str(require_decimal(values[2], context="high")),
                        low=str(require_decimal(values[3], context="low")),
                        close=str(require_decimal(values[4], context="close")),
                    )
                )
        return result

    async def get_option_chain(
        self, symbol: str, expiry: str = "current_week", *, on_date: date | None = None
    ) -> tuple[list[Any], datetime]:
        instrument_key = self._instrument_key(symbol)
        if expiry == "current_week":
            contracts = await self.get_option_contracts()
            today = on_date or datetime.now(UTC).date()
            expiries = sorted(
                {
                    date.fromisoformat(str(row["expiry"])[:10])
                    for row in contracts
                    if date.fromisoformat(str(row["expiry"])[:10]) >= today
                }
            )
            if not expiries:
                raise LiveProviderError("No unexpired option contracts")
            expiry = expiries[0].isoformat()
        payload, _ = await self._get_json(
            "/v2/option/chain", {"instrument_key": instrument_key, "expiry_date": expiry}
        )
        observed_at = datetime.now(UTC)
        return require_list(payload.get("data"), context="Upstox option chain"), observed_at

    async def nse_fo_is_open(self) -> bool:
        payload, _ = await self._get_json("/v2/market/status/NFO")
        data = require_mapping(payload.get("data"), context="Upstox NSE F&O status")
        if data.get("exchange") != "NFO":
            raise LiveProviderError("Upstox returned a different exchange status")
        return data.get("status") == "NORMAL_OPEN"

    async def get_trades(self, symbol: str, limit: int) -> ProviderResult:
        del limit
        return self._unavailable(symbol, ProviderCapability.TRADES)

    async def get_market_depth(self, symbol: str) -> ProviderResult:
        return self._unavailable(symbol, ProviderCapability.MARKET_DEPTH)

    async def get_open_interest(self, symbol: str) -> ProviderResult:
        return self._unavailable(symbol, ProviderCapability.OPEN_INTEREST)

    def _quote_record(self, data: dict[str, Any], instrument_key: str) -> dict[str, Any]:
        for value in data.values():
            record = require_mapping(value, context="Upstox full quote")
            if record.get("instrument_token") == instrument_key:
                return record
        raise LiveProviderError("Upstox quote response does not match the requested instrument")

    def _unavailable(self, symbol: str, capability: ProviderCapability) -> UnavailableCapability:
        self._instrument_key(symbol)
        return UnavailableCapability(
            instrument=symbol,
            capability=capability.value,
            source=self.descriptor.name,
            as_of=datetime.now(UTC),
            reason="This capability is not enabled by the configured Upstox adapter.",
        )


def _history_window(timeframe: Timeframe, limit: int) -> timedelta:
    # Covers weekends and market holidays without inventing missing observations.
    nominal_seconds = _TIMEFRAME_SECONDS[timeframe] * limit
    window = timedelta(seconds=nominal_seconds * 2 + 7 * 86_400)
    # Stay within the vendor request window; partial history is never padded.
    cap = timedelta(days=28 if timeframe in {Timeframe.M5, Timeframe.M15} else 90)
    return min(window, cap) if timeframe not in {Timeframe.D1, Timeframe.W1} else window


def _non_negative_decimal(value: object, *, context: str) -> Decimal | None:
    if value is None:
        return None
    try:
        decimal = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise LiveProviderError(f"{context} contains an invalid numeric value") from exc
    if not decimal.is_finite() or decimal < 0:
        raise LiveProviderError(f"{context} cannot be negative")
    return decimal
