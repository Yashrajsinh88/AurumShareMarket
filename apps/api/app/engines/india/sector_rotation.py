from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from app.engines.gold.schemas import Availability
from app.engines.india.indicators import clamp_score, percentage_return, weighted_score
from app.engines.india.schemas import (
    ConstituentObservation,
    SectorRotationState,
    SectorSeriesObservation,
    SectorStrength,
)
from app.engines.india.version import INDIA_INTELLIGENCE_ENGINE_VERSION


def _volume_ratio(values: list[Decimal]) -> Decimal | None:
    if len(values) < 21:
        return None
    average = sum(values[-21:-1], Decimal(0)) / Decimal(20)
    return (values[-1] / average).quantize(Decimal("0.01")) if average > 0 else None


def _breadth(sector: str, constituents: list[ConstituentObservation]) -> Decimal | None:
    items = [item for item in constituents if item.sector == sector]
    if not items:
        return None
    advancers = sum(item.current_price > item.previous_close for item in items)
    return (Decimal(advancers) / Decimal(len(items)) * Decimal(100)).quantize(Decimal("0.01"))


def calculate_sector_rotation(
    sectors: list[SectorSeriesObservation],
    benchmark_closes: list[Decimal],
    constituents: list[ConstituentObservation],
    as_of: datetime,
) -> SectorRotationState:
    benchmark_5d = percentage_return(benchmark_closes, 5)
    candidates: list[SectorStrength] = []
    for sector in sectors:
        returns = {periods: percentage_return(sector.closes, periods) for periods in (1, 5, 20)}
        if returns[5] is None or benchmark_5d is None:
            continue
        relative_5d = returns[5] - benchmark_5d
        sector_breadth = _breadth(sector.sector, constituents)
        volume_ratio = _volume_ratio(sector.volumes)
        missing: list[str] = []
        components: dict[str, tuple[int, Decimal]] = {
            "sector_return": (
                clamp_score(Decimal(50) + returns[5] * Decimal(4)),
                Decimal("0.20"),
            ),
            "relative_strength": (
                clamp_score(Decimal(50) + relative_5d * Decimal(6)),
                Decimal("0.30"),
            ),
        }
        if sector_breadth is None:
            missing.append("constituent_breadth")
        else:
            components["breadth"] = (clamp_score(sector_breadth), Decimal("0.20"))
        available_returns = [value for value in returns.values() if value is not None]
        if available_returns:
            normalized_momentum = sum(available_returns, Decimal(0)) / Decimal(
                len(available_returns)
            )
            components["momentum"] = (
                clamp_score(Decimal(50) + normalized_momentum * Decimal(5)),
                Decimal("0.20"),
            )
        else:
            missing.append("multi_lookback_momentum")
        if volume_ratio is None:
            missing.append("volume_confirmation")
        else:
            components["volume"] = (
                clamp_score(Decimal(50) + (volume_ratio - Decimal(1)) * Decimal(40)),
                Decimal("0.10"),
            )
        score = weighted_score(components)
        if score is None:
            continue
        candidates.append(
            SectorStrength(
                sector=sector.sector,
                index_symbol=sector.index_symbol,
                score=score,
                rank=1,
                return_1d=returns[1],
                return_5d=returns[5],
                return_20d=returns[20],
                relative_return_5d=relative_5d,
                breadth_percent=sector_breadth,
                volume_ratio=volume_ratio,
                component_scores={name: value[0] for name, value in components.items()},
                missing_components=missing,
                freshness=sector.freshness,
                quality=sector.quality,
            )
        )
    ranked = [
        item.model_copy(update={"rank": index})
        for index, item in enumerate(
            sorted(candidates, key=lambda item: (-item.score, item.sector)), start=1
        )
    ]
    availability = (
        Availability.AVAILABLE
        if len(ranked) == len(sectors) and bool(ranked)
        else Availability.PARTIAL
        if ranked
        else Availability.UNAVAILABLE
    )
    reason = None
    if not ranked:
        reason = "No sector has sufficient time-bounded history for ranking."
    elif len(ranked) < len(sectors):
        reason = "Sector rotation uses partial configured-sector coverage."
    return SectorRotationState(
        as_of=as_of,
        engine_version=INDIA_INTELLIGENCE_ENGINE_VERSION,
        availability=availability,
        expected_sectors=len(sectors),
        ranked_sectors=len(ranked),
        rankings=ranked,
        strongest=ranked[0].sector if ranked else None,
        weakest=ranked[-1].sector if ranked else None,
        reason=reason,
    )
