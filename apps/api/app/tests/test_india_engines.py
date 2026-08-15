from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

from app.engines.gold.schemas import Availability
from app.engines.india.breadth import calculate_breadth
from app.engines.india.relative_strength import calculate_relative_strength
from app.engines.india.schemas import (
    BreadthLabel,
    ConstituentObservation,
    RelativeStrengthLabel,
    SectorSeriesObservation,
)
from app.engines.india.sector_rotation import calculate_sector_rotation
from app.schemas.common import DataQuality, Freshness

AS_OF = datetime(2026, 8, 15, 10, tzinfo=UTC)


def _observation(
    symbol: str,
    sector: str,
    current: str,
    previous: str,
    closes: list[Decimal],
    *,
    quality: DataQuality = DataQuality.VALID,
) -> ConstituentObservation:
    return ConstituentObservation(
        symbol=symbol,
        sector=sector,
        current_price=Decimal(current),
        previous_close=Decimal(previous),
        closes=closes,
        current_volume=Decimal("1000"),
        volumes=[Decimal("900")] * 20 + [Decimal("1100")],
        freshness=Freshness.HISTORICAL,
        quality=quality,
    )


def test_breadth_calculates_only_valid_covered_metrics() -> None:
    history = [Decimal(index) for index in range(1, 253)]
    observations = [
        _observation("A", "IT", "300", "290", [*history, Decimal("300")]),
        _observation("B", "IT", "280", "270", [*history, Decimal("280")]),
        _observation("C", "BANKS", "260", "250", [*history, Decimal("260")]),
        _observation("D", "BANKS", "240", "250", [*history, Decimal("240")]),
        _observation("E", "AUTO", "230", "240", [*history, Decimal("230")]),
        _observation(
            "INVALID",
            "AUTO",
            "220",
            "210",
            [*history, Decimal("220")],
            quality=DataQuality.INVALID,
        ),
    ]

    state = calculate_breadth(observations, AS_OF)

    assert state.availability is Availability.PARTIAL
    assert state.valid_constituents == 5
    assert state.advancers == 3
    assert state.decliners == 2
    assert state.advance_decline_ratio == Decimal("1.50")
    assert state.label is BreadthLabel.POSITIVE
    assert state.new_highs == 3
    assert state.new_lows == 0
    assert state.percent_above_200dma is not None
    assert state.coverage_percent == Decimal("83.33")


def test_breadth_refuses_a_market_interpretation_for_tiny_coverage() -> None:
    observations = [_observation("A", "IT", "101", "100", [Decimal("90")] * 20 + [Decimal("101")])]

    state = calculate_breadth(observations, AS_OF)

    assert state.label is BreadthLabel.INSUFFICIENT_COVERAGE
    assert state.availability is Availability.PARTIAL
    assert state.reason is not None


def test_sector_rotation_ranks_relative_strength_not_probability() -> None:
    benchmark = [Decimal(100) + Decimal(index) / Decimal(10) for index in range(30)]
    sectors = [
        SectorSeriesObservation(
            sector="IT",
            index_symbol="NIFTYIT",
            closes=[Decimal(100) + Decimal(index) for index in range(30)],
            volumes=[Decimal("1000")] * 20 + [Decimal("1400")],
            freshness=Freshness.HISTORICAL,
            quality=DataQuality.VALID,
        ),
        SectorSeriesObservation(
            sector="BANKS",
            index_symbol="BANKNIFTY",
            closes=[Decimal(100) - Decimal(index) / Decimal(4) for index in range(30)],
            volumes=[Decimal("1000")] * 21,
            freshness=Freshness.HISTORICAL,
            quality=DataQuality.VALID,
        ),
    ]
    constituents = [
        _observation("TCS", "IT", "110", "100", [Decimal(100)] * 20 + [Decimal(110)]),
        _observation("INFY", "IT", "108", "100", [Decimal(100)] * 20 + [Decimal(108)]),
        _observation("SBIN", "BANKS", "95", "100", [Decimal(100)] * 20 + [Decimal(95)]),
    ]

    state = calculate_sector_rotation(sectors, benchmark, constituents, AS_OF)

    assert state.availability is Availability.AVAILABLE
    assert state.strongest == "IT"
    assert state.weakest == "BANKS"
    assert state.rankings[0].score > state.rankings[1].score
    assert state.rankings[0].component_scores


def test_relative_strength_keeps_market_and_sector_comparisons_separate() -> None:
    observation = _observation(
        "TCS",
        "IT",
        "140",
        "130",
        [Decimal(100) + Decimal(index) * Decimal(2) for index in range(21)],
    )
    market = [Decimal(100) + Decimal(index) / Decimal(5) for index in range(21)]
    sector = [Decimal(100) + Decimal(index) / Decimal(2) for index in range(21)]

    state = calculate_relative_strength(
        observation,
        "Tata Consultancy Services",
        AS_OF,
        "NIFTY",
        market,
        "NIFTYIT",
        sector,
    )

    assert state.availability is Availability.AVAILABLE
    assert state.versus_market is RelativeStrengthLabel.STRONG
    assert state.versus_sector is RelativeStrengthLabel.STRONG
    assert state.score is not None and state.score > 50
    assert state.market_relative_5d is not None
    assert state.sector_relative_5d is not None
