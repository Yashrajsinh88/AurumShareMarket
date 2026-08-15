from __future__ import annotations

import asyncio
from collections import deque
from datetime import UTC, datetime
from decimal import Decimal

from app.schemas.common import DataMode, DataQuality, Freshness
from app.schemas.market_data import NormalizedCandle, NormalizedQuote


class DataQualityError(ValueError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


class DataQualityEngine:
    def __init__(self, abnormal_price_change_ratio: float, seen_capacity: int = 20_000) -> None:
        self._abnormal_ratio = Decimal(str(abnormal_price_change_ratio))
        self._last_quote_timestamp: dict[tuple[str, str], datetime] = {}
        self._last_quote_value: dict[tuple[str, str], Decimal] = {}
        self._seen_queue: deque[tuple[str, str, datetime]] = deque(maxlen=seen_capacity)
        self._seen: set[tuple[str, str, datetime]] = set()
        self._lock = asyncio.Lock()

    @staticmethod
    def classify_freshness(
        data_mode: DataMode, source_timestamp: datetime, live_threshold_seconds: int
    ) -> Freshness:
        if data_mode is DataMode.DEMO:
            return Freshness.HISTORICAL
        timestamp = source_timestamp.astimezone(UTC)
        age_seconds = (datetime.now(UTC) - timestamp).total_seconds()
        if age_seconds <= live_threshold_seconds:
            return Freshness.LIVE
        if age_seconds <= live_threshold_seconds * 4:
            return Freshness.DELAYED
        return Freshness.STALE

    async def validate_quote(self, quote: NormalizedQuote) -> NormalizedQuote:
        if quote.value <= 0:
            raise DataQualityError("NON_POSITIVE_PRICE", "quote value must be positive")
        key = (quote.instrument, quote.source)
        event_key = (*key, quote.source_timestamp)
        async with self._lock:
            previous_timestamp = self._last_quote_timestamp.get(key)
            if previous_timestamp and quote.source_timestamp < previous_timestamp:
                raise DataQualityError("TIMESTAMP_REVERSAL", "quote timestamp moved backwards")
            if event_key in self._seen:
                raise DataQualityError("DUPLICATE_TICK", "duplicate quote observation")
            previous_value = self._last_quote_value.get(key)
            if (
                previous_value
                and abs(quote.value - previous_value) / previous_value > self._abnormal_ratio
            ):
                raise DataQualityError("ABNORMAL_SPIKE", "quote exceeds configured spike threshold")
            if len(self._seen_queue) == self._seen_queue.maxlen:
                self._seen.discard(self._seen_queue[0])
            self._seen_queue.append(event_key)
            self._seen.add(event_key)
            self._last_quote_timestamp[key] = quote.source_timestamp
            self._last_quote_value[key] = quote.value
        return quote

    @staticmethod
    def validate_candle(candle: NormalizedCandle) -> NormalizedCandle:
        if candle.quality in {DataQuality.INVALID, DataQuality.UNAVAILABLE}:
            raise DataQualityError("INVALID_CANDLE_QUALITY", "candle is not usable")
        if candle.high < max(candle.open, candle.close):
            raise DataQualityError("INVALID_OHLC_HIGH", "high is below open or close")
        if candle.low > min(candle.open, candle.close):
            raise DataQualityError("INVALID_OHLC_LOW", "low is above open or close")
        if candle.high < candle.low:
            raise DataQualityError("INVALID_OHLC_RANGE", "high is below low")
        return candle
