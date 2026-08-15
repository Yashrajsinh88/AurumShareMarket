from __future__ import annotations

from app.engines.setups.schemas import (
    SetupComponentKey,
    SetupMarket,
    SetupScoringProfile,
)

GOLD_COMPONENT_KEYS = frozenset(
    {
        SetupComponentKey.STRUCTURE,
        SetupComponentKey.LIQUIDITY,
        SetupComponentKey.FLOW,
        SetupComponentKey.MACRO,
        SetupComponentKey.BREAKOUT_QUALITY,
        SetupComponentKey.SESSION_CONTEXT,
        SetupComponentKey.NEWS_EVENTS,
        SetupComponentKey.LOCATION,
    }
)

INDIA_COMPONENT_KEYS = frozenset(
    {
        SetupComponentKey.STRUCTURE,
        SetupComponentKey.VOLUME,
        SetupComponentKey.LIQUIDITY,
        SetupComponentKey.RELATIVE_STRENGTH,
        SetupComponentKey.SECTOR,
        SetupComponentKey.MARKET_BREADTH,
        SetupComponentKey.NEWS,
        SetupComponentKey.LOCATION_RISK,
    }
)


def build_profiles(
    *,
    gold_weights: dict[str, int],
    india_weights: dict[str, int],
    ready_threshold: int,
    forming_threshold: int,
    minimum_completeness: int,
    gold_horizon_minutes: int,
    india_horizon_minutes: int,
) -> dict[SetupMarket, SetupScoringProfile]:
    parsed_gold = {SetupComponentKey(key): value for key, value in gold_weights.items()}
    parsed_india = {SetupComponentKey(key): value for key, value in india_weights.items()}
    if set(parsed_gold) != GOLD_COMPONENT_KEYS:
        raise ValueError("Gold setup weights do not match the required component set")
    if set(parsed_india) != INDIA_COMPONENT_KEYS:
        raise ValueError("India setup weights do not match the required component set")
    return {
        SetupMarket.GOLD: SetupScoringProfile(
            name="GOLD_V1",
            market=SetupMarket.GOLD,
            weights=parsed_gold,
            ready_threshold=ready_threshold,
            forming_threshold=forming_threshold,
            minimum_completeness=minimum_completeness,
            horizon_minutes=gold_horizon_minutes,
        ),
        SetupMarket.INDIA: SetupScoringProfile(
            name="INDIA_EQUITY_V1",
            market=SetupMarket.INDIA,
            weights=parsed_india,
            ready_threshold=ready_threshold,
            forming_threshold=forming_threshold,
            minimum_completeness=minimum_completeness,
            horizon_minutes=india_horizon_minutes,
        ),
    }
