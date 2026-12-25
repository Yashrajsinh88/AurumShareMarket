from datetime import date
from decimal import Decimal
from typing import cast

import pytest
from pydantic import SecretStr

from app.api.v1 import strategies
from app.core.config import Settings
from app.models.user import User
from app.providers.upstox import UpstoxMarketDataProvider
from app.schemas.common import Timeframe
from app.services.nse_calendar import NSE_FO_CLOSED_2026


@pytest.mark.asyncio
@pytest.mark.parametrize("provider_name", ["upstox", "twelve_upstox"])
async def test_spot_backtest_uses_upstox_in_both_live_provider_modes(
    monkeypatch: pytest.MonkeyPatch, provider_name: str
) -> None:
    settings = Settings(
        _env_file=None,
        data_mode="live",
        live_provider_enabled=True,
        live_provider_name=provider_name,
        twelve_data_api_key=SecretStr("test-only") if provider_name == "twelve_upstox" else None,
        upstox_access_token=SecretStr("test-only"),
        upstox_symbol_map={"NIFTY": "NSE_INDEX|Nifty 50"},
    )
    calls: list[str] = []

    async def fake_candles(self: object, symbol: str, *args: object) -> list[object]:
        calls.append(symbol)
        return []

    expected = object()
    monkeypatch.setattr(UpstoxMarketDataProvider, "get_historical_candles", fake_candles)

    def fake_backtest(*args: object, **kwargs: object) -> object:
        assert kwargs["known_closed_days"] == NSE_FO_CLOSED_2026
        return expected

    monkeypatch.setattr(strategies, "run_spot_backtest", fake_backtest)
    result = await strategies.spot_backtest(
        "nifty-orb",
        date(2026, 11, 12),
        date(2026, 11, 13),
        settings,
        cast(User, object()),
        Decimal(2),
        Timeframe.M5,
    )
    assert result is expected
    assert calls == ["NIFTY"]
