from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum


class AnalysisProfile(StrEnum):
    GOLD = "GOLD"
    INDIA_INDEX = "INDIA_INDEX"
    INDIA_EQUITY = "INDIA_EQUITY"


@dataclass(frozen=True, slots=True)
class EngineConfig:
    profile: AnalysisProfile
    atr_period: int
    pivot_left_bars: int
    pivot_right_bars: int
    minimum_swing_atr: Decimal
    external_swing_atr: Decimal
    equal_level_atr: Decimal
    equal_level_ticks: int
    bos_penetration_atr: Decimal
    breakout_penetration_atr: Decimal
    sweep_excursion_atr: Decimal
    zone_width_atr: Decimal
    reclaim_window_bars: int
    failure_window_bars: int
    retest_window_bars: int
    session_timezone: str
    session_hour: int
    session_minute: int
    volume_rules_enabled: bool
    regime_lookback: int = 40


PROFILES: dict[AnalysisProfile, EngineConfig] = {
    AnalysisProfile.GOLD: EngineConfig(
        profile=AnalysisProfile.GOLD,
        atr_period=14,
        pivot_left_bars=3,
        pivot_right_bars=3,
        minimum_swing_atr=Decimal("0.45"),
        external_swing_atr=Decimal("1.25"),
        equal_level_atr=Decimal("0.12"),
        equal_level_ticks=3,
        bos_penetration_atr=Decimal("0.08"),
        breakout_penetration_atr=Decimal("0.18"),
        sweep_excursion_atr=Decimal("0.06"),
        zone_width_atr=Decimal("0.04"),
        reclaim_window_bars=3,
        failure_window_bars=3,
        retest_window_bars=8,
        session_timezone="UTC",
        session_hour=0,
        session_minute=0,
        volume_rules_enabled=False,
    ),
    AnalysisProfile.INDIA_INDEX: EngineConfig(
        profile=AnalysisProfile.INDIA_INDEX,
        atr_period=14,
        pivot_left_bars=3,
        pivot_right_bars=3,
        minimum_swing_atr=Decimal("0.40"),
        external_swing_atr=Decimal("1.10"),
        equal_level_atr=Decimal("0.10"),
        equal_level_ticks=4,
        bos_penetration_atr=Decimal("0.10"),
        breakout_penetration_atr=Decimal("0.20"),
        sweep_excursion_atr=Decimal("0.07"),
        zone_width_atr=Decimal("0.04"),
        reclaim_window_bars=3,
        failure_window_bars=3,
        retest_window_bars=7,
        session_timezone="Asia/Kolkata",
        session_hour=9,
        session_minute=15,
        volume_rules_enabled=True,
    ),
    AnalysisProfile.INDIA_EQUITY: EngineConfig(
        profile=AnalysisProfile.INDIA_EQUITY,
        atr_period=14,
        pivot_left_bars=2,
        pivot_right_bars=3,
        minimum_swing_atr=Decimal("0.50"),
        external_swing_atr=Decimal("1.35"),
        equal_level_atr=Decimal("0.12"),
        equal_level_ticks=3,
        bos_penetration_atr=Decimal("0.12"),
        breakout_penetration_atr=Decimal("0.24"),
        sweep_excursion_atr=Decimal("0.08"),
        zone_width_atr=Decimal("0.05"),
        reclaim_window_bars=3,
        failure_window_bars=3,
        retest_window_bars=6,
        session_timezone="Asia/Kolkata",
        session_hour=9,
        session_minute=15,
        volume_rules_enabled=True,
    ),
}


def get_engine_config(profile: str | AnalysisProfile) -> EngineConfig:
    return PROFILES[AnalysisProfile(profile)]
