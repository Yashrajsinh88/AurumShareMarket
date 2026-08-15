from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from app.engines.market_structure.config import EngineConfig
from app.engines.market_structure.schemas import (
    LiquidityLevel,
    LiquiditySource,
    LiquidityStatus,
    StructureClass,
    SwingLabel,
    SwingPoint,
    SwingType,
)
from app.engines.market_structure.swings import equality_tolerance
from app.engines.market_structure.version import (
    MARKET_STRUCTURE_ENGINE_VERSION,
    deterministic_id,
)
from app.schemas.market_data import NormalizedCandle


@dataclass(slots=True)
class _Period:
    key: object
    start: datetime
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    last_timestamp: datetime

    def update(self, candle: NormalizedCandle) -> None:
        self.high = max(self.high, candle.high)
        self.low = min(self.low, candle.low)
        self.close = candle.close
        self.last_timestamp = candle.timestamp


def _zone(
    price: Decimal, atr: Decimal, tick_size: Decimal, config: EngineConfig
) -> tuple[Decimal, Decimal]:
    half_width = max(tick_size, atr * config.zone_width_atr) / Decimal(2)
    return price - half_width, price + half_width


class CalendarLevelTracker:
    def __init__(self, config: EngineConfig, tick_size: Decimal) -> None:
        self._config = config
        self._tick_size = tick_size
        self._day: _Period | None = None
        self._week: _Period | None = None

    def _session_date(self, timestamp: datetime) -> tuple[date, datetime]:
        zone = ZoneInfo(self._config.session_timezone)
        local = timestamp.astimezone(zone)
        boundary = timedelta(hours=self._config.session_hour, minutes=self._config.session_minute)
        session_date = (local - boundary).date()
        start = datetime.combine(
            session_date,
            time(self._config.session_hour, self._config.session_minute),
            tzinfo=zone,
        ).astimezone(UTC)
        return session_date, start

    @staticmethod
    def _period(key: object, start: datetime, candle: NormalizedCandle) -> _Period:
        return _Period(
            key=key,
            start=start,
            open=candle.open,
            high=candle.high,
            low=candle.low,
            close=candle.close,
            last_timestamp=candle.timestamp,
        )

    def _level(
        self,
        candle: NormalizedCandle,
        atr: Decimal,
        source: LiquiditySource,
        price: Decimal,
        period: _Period,
        *,
        confirmed_at: datetime | None = None,
    ) -> LiquidityLevel:
        lower, upper = _zone(price, atr, self._tick_size, self._config)
        return LiquidityLevel(
            id=deterministic_id(
                MARKET_STRUCTURE_ENGINE_VERSION,
                candle.instrument,
                candle.timeframe,
                source,
                period.start.isoformat(),
            ),
            instrument=candle.instrument,
            timeframe=candle.timeframe,
            source_type=source,
            lower_bound=lower,
            upper_bound=upper,
            reference_price=price,
            strength=78
            if source in {LiquiditySource.PREVIOUS_WEEK_HIGH, LiquiditySource.PREVIOUS_WEEK_LOW}
            else 70,
            touch_count=1,
            first_seen_at=period.start,
            last_seen_at=period.last_timestamp,
            confirmed_at=confirmed_at or candle.timestamp,
            status=LiquidityStatus.ACTIVE,
            engine_version=MARKET_STRUCTURE_ENGINE_VERSION,
            metadata={
                "period_start": period.start.isoformat(),
                "period_end": period.last_timestamp.isoformat(),
            },
        )

    def update(self, candle: NormalizedCandle, atr: Decimal) -> list[LiquidityLevel]:
        session_date, session_start = self._session_date(candle.timestamp)
        emitted: list[LiquidityLevel] = []
        if self._day is None:
            self._day = self._period(session_date, session_start, candle)
        elif self._day.key != session_date:
            previous = self._day
            for source, price in (
                (LiquiditySource.PREVIOUS_DAY_HIGH, previous.high),
                (LiquiditySource.PREVIOUS_DAY_LOW, previous.low),
                (LiquiditySource.PREVIOUS_DAY_OPEN, previous.open),
                (LiquiditySource.PREVIOUS_DAY_CLOSE, previous.close),
            ):
                emitted.append(self._level(candle, atr, source, price, previous))
            self._day = self._period(session_date, session_start, candle)
        else:
            prior_session_extreme = self._day.last_timestamp
            emitted.extend(
                (
                    self._level(
                        candle,
                        atr,
                        LiquiditySource.SESSION_HIGH,
                        self._day.high,
                        self._day,
                        confirmed_at=prior_session_extreme,
                    ),
                    self._level(
                        candle,
                        atr,
                        LiquiditySource.SESSION_LOW,
                        self._day.low,
                        self._day,
                        confirmed_at=prior_session_extreme,
                    ),
                )
            )
            self._day.update(candle)

        iso = session_date.isocalendar()
        week_key = (iso.year, iso.week)
        week_start_date = session_date - timedelta(days=session_date.weekday())
        zone = ZoneInfo(self._config.session_timezone)
        week_start = datetime.combine(
            week_start_date,
            time(self._config.session_hour, self._config.session_minute),
            tzinfo=zone,
        ).astimezone(UTC)
        if self._week is None:
            self._week = self._period(week_key, week_start, candle)
        elif self._week.key != week_key:
            previous_week = self._week
            emitted.extend(
                (
                    self._level(
                        candle,
                        atr,
                        LiquiditySource.PREVIOUS_WEEK_HIGH,
                        previous_week.high,
                        previous_week,
                    ),
                    self._level(
                        candle,
                        atr,
                        LiquiditySource.PREVIOUS_WEEK_LOW,
                        previous_week.low,
                        previous_week,
                    ),
                )
            )
            self._week = self._period(week_key, week_start, candle)
        else:
            self._week.update(candle)
        return emitted


def level_from_external_swing(
    swing: SwingPoint, atr: Decimal, tick_size: Decimal, config: EngineConfig
) -> LiquidityLevel | None:
    if swing.structure_class is not StructureClass.EXTERNAL:
        return None
    source = (
        LiquiditySource.EXTERNAL_SWING_HIGH
        if swing.swing_type is SwingType.HIGH
        else LiquiditySource.EXTERNAL_SWING_LOW
    )
    lower, upper = _zone(swing.price, atr, tick_size, config)
    return LiquidityLevel(
        id=deterministic_id(MARKET_STRUCTURE_ENGINE_VERSION, "liquidity", swing.id),
        instrument=swing.instrument,
        timeframe=swing.timeframe,
        source_type=source,
        lower_bound=lower,
        upper_bound=upper,
        reference_price=swing.price,
        strength=swing.strength,
        touch_count=1,
        first_seen_at=swing.pivot_timestamp,
        last_seen_at=swing.confirmed_at,
        confirmed_at=swing.confirmed_at,
        status=LiquidityStatus.ACTIVE,
        engine_version=MARKET_STRUCTURE_ENGINE_VERSION,
        metadata={"swing_id": swing.id, "swing_label": swing.label.value},
    )


def update_equal_level(
    swing: SwingPoint,
    swings: list[SwingPoint],
    levels: list[LiquidityLevel],
    atr: Decimal,
    tick_size: Decimal,
    config: EngineConfig,
) -> LiquidityLevel | None:
    if swing.label not in {SwingLabel.EQH, SwingLabel.EQL}:
        return None
    source = (
        LiquiditySource.EQUAL_HIGHS
        if swing.swing_type is SwingType.HIGH
        else LiquiditySource.EQUAL_LOWS
    )
    tolerance = equality_tolerance(atr, tick_size, config)
    existing = [
        level
        for level in levels
        if level.source_type is source
        and level.status is LiquidityStatus.ACTIVE
        and abs(level.reference_price - swing.price) <= tolerance
    ]
    if existing:
        level = existing[-1]
        touches = level.touch_count + 1
        representative = (level.reference_price * level.touch_count + swing.price) / Decimal(
            touches
        )
        lower, upper = _zone(representative, atr, tick_size, config)
        return level.model_copy(
            update={
                "lower_bound": lower,
                "upper_bound": upper,
                "reference_price": representative,
                "touch_count": touches,
                "last_seen_at": swing.confirmed_at,
                "strength": min(100, level.strength + 5),
            }
        )
    comparable = [
        item
        for item in swings[:-1]
        if item.swing_type is swing.swing_type
        and item.structure_class is swing.structure_class
        and abs(item.price - swing.price) <= tolerance
    ]
    if not comparable:
        return None
    previous = comparable[-1]
    representative = (previous.price + swing.price) / Decimal(2)
    lower, upper = _zone(representative, atr, tick_size, config)
    return LiquidityLevel(
        id=deterministic_id(
            MARKET_STRUCTURE_ENGINE_VERSION,
            source,
            previous.id,
            swing.id,
        ),
        instrument=swing.instrument,
        timeframe=swing.timeframe,
        source_type=source,
        lower_bound=lower,
        upper_bound=upper,
        reference_price=representative,
        strength=min(100, (previous.strength + swing.strength) // 2 + 8),
        touch_count=2,
        first_seen_at=previous.confirmed_at,
        last_seen_at=swing.confirmed_at,
        confirmed_at=swing.confirmed_at,
        status=LiquidityStatus.ACTIVE,
        engine_version=MARKET_STRUCTURE_ENGINE_VERSION,
        metadata={"swing_ids": [previous.id, swing.id]},
    )
