from datetime import UTC, datetime, timedelta
from decimal import Decimal

from app.models.instrument import Instrument
from app.models.market_data import Candle, Quote
from app.schemas.common import DataMode
from app.services.opportunity_board import _analyze


def test_break_and_historical_range_do_not_become_live_outside_session() -> None:
    now = datetime(2026, 12, 12, 8, 0, tzinfo=UTC)
    instrument = Instrument(symbol="RELIANCE", display_name="Reliance Industries")
    candles = [
        Candle(
            timestamp=now - timedelta(days=80 - day),
            open=Decimal(100 + day),
            high=Decimal(103 + day),
            low=Decimal(98 + day),
            close=Decimal(101 + day),
            quality="VALID",
        )
        for day in range(70)
    ]
    quote = Quote(
        value=Decimal(200),
        source_timestamp=now - timedelta(days=1),
        source="upstox",
        quality="VALID",
    )
    result = _analyze(instrument, quote, candles, now, DataMode.LIVE)
    assert result is not None
    assert result.status == "LAST RECORDED"
    assert result.break_state == "ABOVE PREVIOUS HIGH"
    assert result.previous_high == Decimal(172)
    assert result.range_samples == 60
    assert result.ten_session_low is not None
    assert result.ten_session_high is not None


def test_insufficient_daily_history_is_excluded() -> None:
    now = datetime(2026, 12, 12, tzinfo=UTC)
    instrument = Instrument(symbol="RELIANCE", display_name="Reliance Industries")
    quote = Quote(value=Decimal(100), source_timestamp=now, quality="VALID")
    assert _analyze(instrument, quote, [], now, DataMode.LIVE) is None
