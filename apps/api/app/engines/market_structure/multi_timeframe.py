from __future__ import annotations

from app.engines.market_structure.schemas import MarketStructureSnapshot, MultiTimeframeState
from app.engines.market_structure.version import MARKET_STRUCTURE_ENGINE_VERSION
from app.schemas.common import DataQuality, Freshness, Timeframe

ORDER = [
    Timeframe.W1,
    Timeframe.D1,
    Timeframe.H4,
    Timeframe.H1,
    Timeframe.M30,
    Timeframe.M15,
    Timeframe.M5,
]


def _dominant(states: list[str]) -> str:
    directional = [state for state in states if state in {"BULLISH", "BEARISH"}]
    if not directional:
        return "NEUTRAL"
    if all(state == directional[0] for state in directional):
        return directional[0]
    return "MIXED"


def build_multi_timeframe_state(
    instrument: str, snapshots: dict[Timeframe, MarketStructureSnapshot]
) -> MultiTimeframeState:
    if not snapshots:
        raise ValueError("at least one timeframe snapshot is required")
    structure = {
        timeframe: snapshots[timeframe].external_structure.value
        for timeframe in ORDER
        if timeframe in snapshots
    }
    higher = _dominant(
        [
            structure[item]
            for item in (Timeframe.W1, Timeframe.D1, Timeframe.H4)
            if item in structure
        ]
    )
    intraday_states = [
        snapshots[item].internal_structure.value
        for item in (Timeframe.H1, Timeframe.M15)
        if item in snapshots
    ]
    intraday = _dominant(intraday_states)
    if intraday == "NEUTRAL" and intraday_states:
        intraday = intraday_states[-1]
    lower = (
        snapshots[Timeframe.M5].internal_structure.value if Timeframe.M5 in snapshots else "NEUTRAL"
    )
    directions = [state for state in (higher, intraday, lower) if state in {"BULLISH", "BEARISH"}]
    alignment = (
        "ALIGNED"
        if directions and len(set(directions)) == 1
        else "PARTIAL"
        if directions
        else "NEUTRAL"
    )
    if higher == "BULLISH" and intraday in {"BEARISH", "PULLBACK"}:
        summary = (
            "Higher-timeframe structure remains bullish while intraday structure is correcting."
        )
    elif higher == "BEARISH" and intraday in {"BULLISH", "RECOVERY"}:
        summary = (
            "Higher-timeframe structure remains bearish while intraday structure is recovering."
        )
    elif alignment == "ALIGNED" and higher == "BULLISH":
        summary = "Confirmed structure is bullish across the available hierarchy."
    elif alignment == "ALIGNED" and higher == "BEARISH":
        summary = "Confirmed structure is bearish across the available hierarchy."
    else:
        summary = "Structure is mixed or insufficient across the available hierarchy."
    latest = max(snapshots.values(), key=lambda item: item.as_of)
    freshness = (
        Freshness.STALE
        if any(item.freshness is Freshness.STALE for item in snapshots.values())
        else latest.freshness
    )
    quality = (
        DataQuality.INVALID
        if any(item.data_quality is DataQuality.INVALID for item in snapshots.values())
        else latest.data_quality
    )
    return MultiTimeframeState(
        instrument=instrument,
        as_of=latest.as_of,
        engine_version=MARKET_STRUCTURE_ENGINE_VERSION,
        structure=structure,
        higher_timeframe=higher,
        intraday=intraday,
        lower_timeframe=lower,
        alignment=alignment,
        summary=summary,
        freshness=freshness,
        data_quality=quality,
    )
