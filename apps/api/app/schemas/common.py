from __future__ import annotations

from enum import StrEnum


class DataMode(StrEnum):
    DEMO = "demo"
    LIVE = "live"


class Freshness(StrEnum):
    LIVE = "LIVE"
    DELAYED = "DELAYED"
    EOD = "EOD"
    HISTORICAL = "HISTORICAL"
    STALE = "STALE"
    UNAVAILABLE = "UNAVAILABLE"


class DataQuality(StrEnum):
    VALID = "VALID"
    SUSPECT = "SUSPECT"
    INVALID = "INVALID"
    UNAVAILABLE = "UNAVAILABLE"


class Timeframe(StrEnum):
    M5 = "5m"
    M15 = "15m"
    M30 = "30m"
    H1 = "1h"
    H4 = "4h"
    D1 = "1D"
    W1 = "1W"


TIMEFRAME_SECONDS: dict[Timeframe, int] = {
    Timeframe.M5: 300,
    Timeframe.M15: 900,
    Timeframe.M30: 1800,
    Timeframe.H1: 3600,
    Timeframe.H4: 14400,
    Timeframe.D1: 86400,
    Timeframe.W1: 604800,
}
