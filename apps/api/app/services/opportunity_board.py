from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.instrument import Instrument
from app.models.market_data import Candle, Quote
from app.schemas.common import DataMode, DataQuality

IST = ZoneInfo("Asia/Kolkata")


class StockOpportunity(BaseModel):
    model_config = ConfigDict(frozen=True)

    symbol: str
    name: str
    price: Decimal
    quote_time: datetime
    source: str
    status: str
    previous_high: Decimal
    previous_low: Decimal
    break_state: str
    atr14_pct: Decimal | None
    ten_session_low: Decimal | None
    ten_session_high: Decimal | None
    range_samples: int
    data_note: str


class OpportunityBoard(BaseModel):
    model_config = ConfigDict(frozen=True)

    as_of: datetime
    data_mode: DataMode
    coverage: str
    news_status: str
    stocks: list[StockOpportunity]
    unavailable: list[str]


def _percentile(values: list[Decimal], fraction: Decimal) -> Decimal:
    ordered = sorted(values)
    position = (len(ordered) - 1) * fraction
    lower = int(position)
    upper = min(lower + 1, len(ordered) - 1)
    return ordered[lower] + (ordered[upper] - ordered[lower]) * (position - lower)


def _analyze(
    instrument: Instrument, quote: Quote, candles: list[Candle], now: datetime, mode: DataMode
) -> StockOpportunity | None:
    if quote.quality != DataQuality.VALID.value or quote.value <= 0:
        return None
    quote_day = quote.source_timestamp.astimezone(IST).date()
    history = [
        candle
        for candle in candles
        if candle.quality == DataQuality.VALID.value
        and candle.timestamp.astimezone(IST).date() < quote_day
    ]
    if len(history) < 15:
        return None
    previous = history[-1]
    recent = history[-14:]
    true_ranges = [
        max(candle.high - candle.low, abs(candle.high - prior.close), abs(candle.low - prior.close))
        for prior, candle in zip(history[-15:-1], recent, strict=True)
    ]
    atr_pct = sum(true_ranges, Decimal(0)) / Decimal(14) / quote.value * Decimal(100)
    closes = [candle.close for candle in history]
    returns = [closes[index + 10] / closes[index] - Decimal(1) for index in range(len(closes) - 10)]
    low = (
        quote.value * (Decimal(1) + _percentile(returns, Decimal("0.1")))
        if len(returns) >= 30
        else None
    )
    high = (
        quote.value * (Decimal(1) + _percentile(returns, Decimal("0.9")))
        if len(returns) >= 30
        else None
    )
    age = now - quote.source_timestamp.astimezone(UTC)
    session_time = now.astimezone(IST)
    market_open = session_time.weekday() < 5 and (9, 15) <= (
        session_time.hour,
        session_time.minute,
    ) < (15, 30)
    current = mode is DataMode.LIVE and market_open and timedelta(0) <= age <= timedelta(minutes=3)
    status = "CURRENT" if current else "LAST RECORDED"
    break_state = (
        "ABOVE PREVIOUS HIGH"
        if quote.value > previous.high
        else "BELOW PREVIOUS LOW"
        if quote.value < previous.low
        else "INSIDE PREVIOUS RANGE"
    )
    return StockOpportunity(
        symbol=instrument.symbol,
        name=instrument.display_name,
        price=quote.value,
        quote_time=quote.source_timestamp,
        source=quote.source,
        status=status,
        previous_high=previous.high,
        previous_low=previous.low,
        break_state=break_state,
        atr14_pct=atr_pct.quantize(Decimal("0.01")),
        ten_session_low=low.quantize(Decimal("0.01")) if low is not None else None,
        ten_session_high=high.quantize(Decimal("0.01")) if high is not None else None,
        range_samples=len(returns),
        data_note=(
            "Historical 10-session close-return P10/P90, scaled to last quote; "
            "not a forecast or success probability."
        ),
    )


async def build_opportunity_board(session: AsyncSession, mode: DataMode) -> OpportunityBoard:
    now = datetime.now(UTC)
    instruments = list(
        (
            await session.scalars(
                select(Instrument).where(
                    Instrument.market == "INDIA",
                    Instrument.asset_class == "EQUITY",
                    Instrument.enabled.is_(True),
                )
            )
        ).all()
    )
    stocks: list[StockOpportunity] = []
    unavailable: list[str] = []
    for instrument in instruments:
        quote = await session.scalar(
            select(Quote)
            .where(Quote.instrument_id == instrument.id, Quote.data_mode == mode.value)
            .order_by(Quote.source_timestamp.desc())
            .limit(1)
        )
        candles = list(
            (
                await session.scalars(
                    select(Candle)
                    .where(
                        Candle.instrument_id == instrument.id,
                        Candle.data_mode == mode.value,
                        Candle.timeframe == "1D",
                    )
                    .order_by(Candle.timestamp.desc())
                    .limit(160)
                )
            ).all()
        )
        if quote is None:
            unavailable.append(f"{instrument.symbol}: no recorded {mode.value} quote")
            continue
        analyzed = _analyze(instrument, quote, list(reversed(candles)), now, mode)
        if analyzed is None:
            unavailable.append(f"{instrument.symbol}: insufficient valid daily history")
            continue
        stocks.append(analyzed)
    stocks.sort(
        key=lambda item: (item.status != "CURRENT", -(item.atr14_pct or Decimal(0)), item.symbol)
    )
    return OpportunityBoard(
        as_of=now,
        data_mode=mode,
        coverage=f"{len(instruments)} configured NSE equities; not the full exchange",
        news_status="UNAVAILABLE: no authorized news provider configured",
        stocks=stocks,
        unavailable=unavailable,
    )
