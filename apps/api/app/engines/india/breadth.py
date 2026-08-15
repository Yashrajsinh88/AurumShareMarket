from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

from app.engines.gold.schemas import Availability
from app.engines.india.indicators import moving_average
from app.engines.india.schemas import BreadthLabel, ConstituentObservation, IndiaBreadthState
from app.engines.india.version import INDIA_INTELLIGENCE_ENGINE_VERSION
from app.schemas.common import DataQuality, Freshness

MINIMUM_INTERPRETATION_COVERAGE = 5


def _percent(numerator: int, denominator: int) -> Decimal | None:
    if denominator <= 0:
        return None
    return (Decimal(numerator) / Decimal(denominator) * Decimal(100)).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP
    )


def _label(advancers: int, valid: int) -> BreadthLabel:
    if valid < MINIMUM_INTERPRETATION_COVERAGE:
        return BreadthLabel.INSUFFICIENT_COVERAGE
    share = Decimal(advancers) / Decimal(valid) * Decimal(100)
    if share >= 70:
        return BreadthLabel.STRONG
    if share >= 55:
        return BreadthLabel.POSITIVE
    if share > 45:
        return BreadthLabel.MIXED
    if share >= 30:
        return BreadthLabel.WEAK
    return BreadthLabel.VERY_WEAK


def _eligible(item: ConstituentObservation) -> bool:
    return (
        item.current_price > 0
        and item.previous_close > 0
        and item.quality is not DataQuality.INVALID
        and item.freshness not in {Freshness.STALE, Freshness.UNAVAILABLE}
    )


def calculate_breadth(
    observations: list[ConstituentObservation], as_of: object
) -> IndiaBreadthState:
    from datetime import datetime

    if not isinstance(as_of, datetime):
        raise TypeError("as_of must be a datetime")
    valid = [item for item in observations if _eligible(item)]
    universe_size = len(observations)
    coverage = _percent(len(valid), universe_size) or Decimal(0)
    if not valid:
        return IndiaBreadthState(
            as_of=as_of,
            engine_version=INDIA_INTELLIGENCE_ENGINE_VERSION,
            availability=Availability.UNAVAILABLE,
            label=BreadthLabel.INSUFFICIENT_COVERAGE,
            universe_size=universe_size,
            valid_constituents=0,
            coverage_percent=coverage,
            missing_metrics=[
                "advance_decline",
                "new_highs_lows",
                "percent_above_moving_averages",
                "up_down_volume",
            ],
            freshness=Freshness.UNAVAILABLE,
            quality=DataQuality.UNAVAILABLE,
            reason="No valid breadth-eligible constituent observations exist at this timestamp.",
        )

    advancers = sum(item.current_price > item.previous_close for item in valid)
    decliners = sum(item.current_price < item.previous_close for item in valid)
    unchanged = len(valid) - advancers - decliners
    missing: list[str] = []
    ratio = (
        (Decimal(advancers) / Decimal(decliners)).quantize(Decimal("0.01")) if decliners else None
    )
    if ratio is None:
        missing.append("advance_decline_ratio_no_decliners")

    moving_average_values: dict[int, Decimal | None] = {}
    for periods in (20, 50, 200):
        eligible = [
            item
            for item in valid
            if (average := moving_average(item.closes, periods)) is not None
            and item.current_price > average
        ]
        denominator = sum(moving_average(item.closes, periods) is not None for item in valid)
        moving_average_values[periods] = _percent(len(eligible), denominator)
        if denominator == 0:
            missing.append(f"percent_above_{periods}dma")

    high_low_eligible = [item for item in valid if len(item.closes) >= 253]
    new_highs = (
        sum(item.current_price >= max(item.closes[-253:-1]) for item in high_low_eligible)
        if high_low_eligible
        else None
    )
    new_lows = (
        sum(item.current_price <= min(item.closes[-253:-1]) for item in high_low_eligible)
        if high_low_eligible
        else None
    )
    if not high_low_eligible:
        missing.extend(["new_highs_52_week", "new_lows_52_week"])

    volume_items = [item for item in valid if item.current_volume is not None]
    up_volume: Decimal | None = sum(
        (
            (item.current_volume or Decimal(0))
            for item in volume_items
            if item.current_price > item.previous_close
        ),
        start=Decimal(0),
    )
    down_volume: Decimal | None = sum(
        (
            (item.current_volume or Decimal(0))
            for item in volume_items
            if item.current_price < item.previous_close
        ),
        start=Decimal(0),
    )
    if not volume_items:
        up_volume = None
        down_volume = None
        missing.append("up_down_volume")

    full_coverage = len(valid) == universe_size and len(valid) >= MINIMUM_INTERPRETATION_COVERAGE
    availability = Availability.AVAILABLE if full_coverage else Availability.PARTIAL
    reason = None
    if len(valid) < MINIMUM_INTERPRETATION_COVERAGE:
        reason = (
            f"Only {len(valid)} valid constituents are available; at least "
            f"{MINIMUM_INTERPRETATION_COVERAGE} are required for a breadth interpretation."
        )
    elif len(valid) < universe_size:
        reason = "Breadth is calculated from partial universe coverage."
    freshness = (
        Freshness.HISTORICAL
        if any(item.freshness is Freshness.HISTORICAL for item in valid)
        else valid[-1].freshness
    )
    quality = (
        DataQuality.SUSPECT
        if any(item.quality is DataQuality.SUSPECT for item in valid)
        else DataQuality.VALID
    )
    return IndiaBreadthState(
        as_of=as_of,
        engine_version=INDIA_INTELLIGENCE_ENGINE_VERSION,
        availability=availability,
        label=_label(advancers, len(valid)),
        universe_size=universe_size,
        valid_constituents=len(valid),
        coverage_percent=coverage,
        advancers=advancers,
        decliners=decliners,
        unchanged=unchanged,
        advance_decline_ratio=ratio,
        new_highs=new_highs,
        new_lows=new_lows,
        percent_above_20dma=moving_average_values[20],
        percent_above_50dma=moving_average_values[50],
        percent_above_200dma=moving_average_values[200],
        up_volume=up_volume,
        down_volume=down_volume,
        missing_metrics=list(dict.fromkeys(missing)),
        freshness=freshness,
        quality=quality,
        reason=reason,
    )
