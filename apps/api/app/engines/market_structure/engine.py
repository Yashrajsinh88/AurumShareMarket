from __future__ import annotations

from decimal import Decimal
from time import perf_counter

from app.engines.market_structure.config import EngineConfig
from app.engines.market_structure.incremental_state import IncrementalMarketState
from app.engines.market_structure.schemas import MarketStructureSnapshot
from app.schemas.common import Timeframe
from app.schemas.market_data import NormalizedCandle


class MarketStructureEngine:
    def __init__(
        self,
        instrument: str,
        timeframe: Timeframe,
        config: EngineConfig,
        tick_size: Decimal,
    ) -> None:
        self.state = IncrementalMarketState(
            instrument=instrument,
            timeframe=timeframe,
            config=config,
            tick_size=tick_size,
        )
        self.processed_candles = 0
        self.last_processing_ms = 0.0

    def process_candle(self, candle: NormalizedCandle) -> MarketStructureSnapshot:
        started = perf_counter()
        snapshot = self.state.process(candle)
        self.last_processing_ms = (perf_counter() - started) * 1000
        self.processed_candles += 1
        return snapshot

    def replay(self, candles: list[NormalizedCandle]) -> MarketStructureSnapshot:
        if not candles:
            raise ValueError("replay requires at least one candle")
        snapshot: MarketStructureSnapshot | None = None
        for candle in candles:
            snapshot = self.process_candle(candle)
        if snapshot is None:  # pragma: no cover - guarded by the empty check
            raise RuntimeError("replay produced no snapshot")
        return snapshot

    def snapshot(self) -> MarketStructureSnapshot:
        return self.state.snapshot()
