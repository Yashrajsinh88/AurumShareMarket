from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from app.engines.gold.schemas import Availability
from app.engines.india.indicators import clamp_score, percentage_return, weighted_score
from app.engines.india.schemas import (
    ConstituentObservation,
    RelativeStrengthLabel,
    RelativeStrengthSnapshot,
)
from app.engines.india.version import INDIA_INTELLIGENCE_ENGINE_VERSION


def _comparison(
    stock: dict[int, Decimal | None], benchmark: dict[int, Decimal | None]
) -> tuple[int | None, RelativeStrengthLabel, dict[int, Decimal], list[str]]:
    components: dict[str, tuple[int, Decimal]] = {}
    deltas: dict[int, Decimal] = {}
    missing: list[str] = []
    weights = {1: Decimal("0.2"), 5: Decimal("0.35"), 20: Decimal("0.45")}
    sensitivity = {1: Decimal(8), 5: Decimal(5), 20: Decimal(3)}
    for periods in (1, 5, 20):
        stock_return = stock[periods]
        benchmark_return = benchmark[periods]
        if stock_return is None or benchmark_return is None:
            missing.append(f"{periods}d_relative_return")
            continue
        delta = stock_return - benchmark_return
        deltas[periods] = delta
        components[f"{periods}d"] = (
            clamp_score(Decimal(50) + delta * sensitivity[periods]),
            weights[periods],
        )
    score = weighted_score(components)
    if score is None:
        label = RelativeStrengthLabel.UNAVAILABLE
    elif score >= 60:
        label = RelativeStrengthLabel.STRONG
    elif score <= 40:
        label = RelativeStrengthLabel.WEAK
    else:
        label = RelativeStrengthLabel.NEUTRAL
    return score, label, deltas, missing


def calculate_relative_strength(
    observation: ConstituentObservation,
    company: str,
    as_of: datetime,
    benchmark_symbol: str,
    benchmark_closes: list[Decimal],
    sector_benchmark_symbol: str | None,
    sector_closes: list[Decimal] | None,
) -> RelativeStrengthSnapshot:
    stock_returns = {
        periods: percentage_return(observation.closes, periods) for periods in (1, 5, 20)
    }
    market_returns = {
        periods: percentage_return(benchmark_closes, periods) for periods in (1, 5, 20)
    }
    market_score, market_label, market_deltas, missing = _comparison(stock_returns, market_returns)
    sector_score: int | None = None
    sector_label = RelativeStrengthLabel.UNAVAILABLE
    sector_deltas: dict[int, Decimal] = {}
    if sector_closes is not None:
        sector_returns = {
            periods: percentage_return(sector_closes, periods) for periods in (1, 5, 20)
        }
        sector_score, sector_label, sector_deltas, sector_missing = _comparison(
            stock_returns, sector_returns
        )
        missing.extend(f"sector_{item}" for item in sector_missing)
    else:
        missing.append("sector_benchmark")

    score_components: dict[str, tuple[int, Decimal]] = {}
    if market_score is not None:
        score_components["market"] = (market_score, Decimal("0.65"))
    if sector_score is not None:
        score_components["sector"] = (sector_score, Decimal("0.35"))
    score = weighted_score(score_components)
    if score is None:
        availability = Availability.UNAVAILABLE
        reason = "No valid benchmark-relative return horizon is available."
    elif sector_score is None:
        availability = Availability.PARTIAL
        reason = "Market-relative strength is available; sector comparison is unavailable."
    else:
        availability = Availability.AVAILABLE
        reason = None
    return RelativeStrengthSnapshot(
        symbol=observation.symbol,
        company=company,
        sector=observation.sector,
        as_of=as_of,
        engine_version=INDIA_INTELLIGENCE_ENGINE_VERSION,
        availability=availability,
        score=score,
        versus_market=market_label,
        versus_sector=sector_label,
        stock_return_1d=stock_returns[1],
        stock_return_5d=stock_returns[5],
        stock_return_20d=stock_returns[20],
        market_relative_5d=market_deltas.get(5),
        sector_relative_5d=sector_deltas.get(5),
        benchmark_symbol=benchmark_symbol,
        sector_benchmark_symbol=sector_benchmark_symbol,
        missing_components=list(dict.fromkeys(missing)),
        freshness=observation.freshness,
        quality=observation.quality,
        reason=reason,
    )
