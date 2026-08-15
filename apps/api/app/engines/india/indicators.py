from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal


def percentage_return(values: list[Decimal], periods: int) -> Decimal | None:
    if periods < 1 or len(values) <= periods:
        return None
    baseline = values[-(periods + 1)]
    if baseline <= 0:
        return None
    return ((values[-1] - baseline) / baseline * Decimal(100)).quantize(
        Decimal("0.0001"), rounding=ROUND_HALF_UP
    )


def moving_average(values: list[Decimal], periods: int) -> Decimal | None:
    if periods < 1 or len(values) < periods:
        return None
    window = values[-periods:]
    return sum(window, Decimal(0)) / Decimal(periods)


def clamp_score(value: Decimal) -> int:
    bounded = min(Decimal(100), max(Decimal(0), value))
    return int(bounded.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def weighted_score(components: dict[str, tuple[int, Decimal]]) -> int | None:
    if not components:
        return None
    total_weight = sum((weight for _, weight in components.values()), Decimal(0))
    if total_weight <= 0:
        return None
    weighted = sum((Decimal(score) * weight for score, weight in components.values()), Decimal(0))
    return clamp_score(weighted / total_weight)
