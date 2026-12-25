"""Synthetic fixtures test execution mechanics, never evidence of strategy returns."""

import gzip
import json
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal as D
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest
from pydantic import SecretStr, ValidationError

from app.core.config import Settings
from app.schemas.common import DataMode, DataQuality, Freshness, Timeframe
from app.schemas.market_data import NormalizedCandle
from app.services import equity_swing_runner as runner
from app.services.equity_swing import (
    ActionBoundary,
    DeliveryCosts,
    EquityDataset,
    SwingConfig,
    daily_rows,
)
from app.services.equity_swing import run_equity_swing as run_engine
from app.services.equity_swing_runner import load_dataset, save_dataset, write_report


def run_equity_swing(dataset: EquityDataset, config: SwingConfig) -> dict[str, Any]:
    return run_engine(dataset, config)


def fixture() -> tuple[EquityDataset, SwingConfig, list[date]]:
    day = date(2022, 9, 1)
    days = []
    while day <= date(2026, 1, 2):
        if day.weekday() < 5:
            days.append(day)
        day += timedelta(days=1)
    now = datetime(2026, 1, 3, tzinfo=UTC)
    candles = {}
    for symbol in ["NIFTY", "TEST"]:
        candles[symbol] = [
            NormalizedCandle(
                instrument=symbol,
                timeframe=Timeframe.D1,
                timestamp=datetime.combine(d, datetime.min.time(), UTC),
                open=D(100),
                high=D(101),
                low=D(99),
                close=D(100),
                source="upstox",
                received_at=now,
                latency_ms=0,
                freshness=Freshness.HISTORICAL,
                quality=DataQuality.VALID,
                data_mode=DataMode.LIVE,
            )
            for d in days
        ]
    dataset = EquityDataset(
        fetched_at=now,
        selection_date=now.date(),
        start=date(2023, 1, 2),
        end=days[-1],
        instrument_keys={"NIFTY": "index", "TEST": "stock"},
        current_symbols={"TEST": "TEST"},
        candles=candles,
        fetch_errors={},
        actions=[],
    )
    config = SwingConfig(
        capital=D(10000),
        risk_amount=D(100),
        costs=DeliveryCosts(
            brokerage_buy=D(20),
            brokerage_sell=D(20),
            buy_tax_bps=D(12),
            sell_tax_bps=D(11),
            dp_sell=D("23.6"),
            slippage_bps=D(5),
        ),
    )
    return dataset, config, days


def change(dataset: EquityDataset, index: int, **prices: int) -> None:
    dataset.candles["TEST"][index] = dataset.candles["TEST"][index].model_copy(
        update={key: D(value) for key, value in prices.items()}
    )


def setup_signal(dataset: EquityDataset, index: int = -12) -> None:
    change(dataset, index, open=100, high=104, low=99, close=103)
    for i in range(index + 1, 0):
        change(dataset, i, open=104, high=105, low=103, close=104)


def test_next_open_atr_sizing_costs_and_tenth_session() -> None:
    dataset, config, days = fixture()
    setup_signal(dataset)
    report = run_equity_swing(dataset, config)
    trade = report["trades"][0]
    assert trade["signal_day"] == days[-12].isoformat()
    assert trade["entry_day"] == days[-11].isoformat()
    assert D(trade["raw_entry"]) == 104
    assert D(trade["atr"]) == D(31) / 14
    assert trade["quantity"] == int(D(100) / (D(31) / 7))
    assert D(trade["stop"]) == 104 - D(31) / 7
    assert trade["exit_day"] == days[-2].isoformat()
    assert trade["reason"] == "Tenth session close"
    assert D(trade["net_pnl"]) < -D("63.6")
    assert report["combined"]["judgement"] == "too few to judge"
    assert report["combined_latest_12_months"]["trades"] == 1


@pytest.mark.parametrize(
    ("prices", "reason", "exit_price"),
    [
        ({"open": 70, "high": 71, "low": 69, "close": 70}, "Gap stop", D(70)),
        ({"open": 98, "high": 99, "low": 97, "close": 98}, "Gap stop", D(98)),
        ({"open": 112, "high": 113, "low": 111, "close": 112}, "Target at open", None),
        ({"open": 104, "high": 115, "low": 98, "close": 104}, "Stop", None),
        ({"open": 104, "high": 115, "low": 103, "close": 104}, "Target", None),
    ],
)
def test_gap_and_ambiguous_fills(prices: dict[str, int], reason: str, exit_price: D | None) -> None:
    dataset, config, _ = fixture()
    setup_signal(dataset)
    change(dataset, -10, **prices)
    trade = run_equity_swing(dataset, config)["trades"][0]
    assert trade["reason"] == reason
    expected = exit_price or D(trade["stop"] if reason == "Stop" else trade["target"])
    assert D(trade["raw_exit"]) == expected
    assert D(trade["exit_fill"]) == expected * D("0.9995")


@pytest.mark.parametrize("missing", [-20, -11, -10])
def test_missing_sessions(missing: int) -> None:
    dataset, config, days = fixture()
    setup_signal(dataset)
    del dataset.candles["TEST"][missing]
    report = run_equity_swing(dataset, config)
    assert days[missing] in report["per_stock"]["TEST"]["missing_sessions"]
    if missing == -10:
        assert report["invalid_trades"] == 1
        assert report["combined"]["trades"] == 0
        assert report["remaining_cash"] < config.capital
    else:
        assert not report["trades"]


def test_corporate_action_blocks_windows_and_invalidates_trade() -> None:
    for offset, invalid in [(-20, 0), (-10, 1)]:
        dataset, config, days = fixture()
        setup_signal(dataset)
        dataset.actions = [
            ActionBoundary(
                symbol="TEST",
                day=days[offset],
                kind="demerger",
                share_factor=None,
                source="test fixture",
            )
        ]
        report = run_equity_swing(dataset, config)
        assert report["invalid_trades"] == invalid
        assert report["combined"]["trades"] == 0
        assert report["adjustment_audit"][0]["crossing_allowed"] is False


def test_open_trade_excluded_and_zero_quantity_reported() -> None:
    dataset, config, _ = fixture()
    setup_signal(dataset, -3)
    report = run_equity_swing(dataset, config)
    assert report["open_trades"] == 1
    assert report["combined"]["trades"] == 0
    config.risk_amount = D("0.01")
    report = run_equity_swing(dataset, config)
    assert not report["trades"]
    assert report["skipped"][0]["reason"] == "quantity is 0"


def test_cash_cap_and_checksum_replay(tmp_path: Path) -> None:
    dataset, config, _ = fixture()
    setup_signal(dataset)
    config.capital = D(500)
    config.risk_amount = D(10000)
    path = tmp_path / "snapshot.json"
    checksum = save_dataset(path, dataset)
    replay, actual = load_dataset(path)
    assert checksum == actual
    report = run_equity_swing(replay, config)
    assert report["trades"][0]["quantity"] == 4
    assert report == run_equity_swing(dataset, config)
    write_report(tmp_path / "output", replay, checksum, config)
    exported = json.loads((tmp_path / "output/report.json").read_text())
    assert exported["dataset_sha256"] == checksum
    assert "Tenth session close" in (tmp_path / "output/trades.csv").read_text()
    path.write_text(path.read_text() + " ")
    with pytest.raises(ValueError, match="checksum"):
        load_dataset(path)


def test_no_implicit_costs_or_fixed_quantity() -> None:
    with pytest.raises(ValidationError):
        DeliveryCosts.model_validate({"brokerage_buy": 20})
    dataset, config, _ = fixture()
    bad: dict[str, Any] = config.model_dump()
    bad["quantity"] = 1
    with pytest.raises(ValidationError):
        SwingConfig.model_validate(bad)
    dataset.start = date(2025, 1, 1)
    with pytest.raises(ValueError, match="three"):
        run_equity_swing(dataset, config)


def test_reject_demo_duplicate_unfinished() -> None:
    dataset, _, _ = fixture()
    bar = dataset.candles["TEST"][0]
    for bars, now in [
        ([bar, bar], dataset.fetched_at),
        ([bar.model_copy(update={"data_mode": DataMode.DEMO})], dataset.fetched_at),
        ([bar], bar.timestamp),
    ]:
        with pytest.raises(ValueError):
            daily_rows("TEST", bars, now)


def test_exit_day_signal_and_entry_uses_only_prior_information() -> None:
    dataset, config, days = fixture()
    setup_signal(dataset)
    change(dataset, -10, open=104, high=114, low=103, close=113)
    change(dataset, -9, open=114, high=115, low=113, close=114)
    report = run_equity_swing(dataset, config)
    assert report["trades"][1]["signal_day"] == days[-10].isoformat()
    assert report["trades"][1]["entry_day"] == days[-9].isoformat()
    original = report["trades"][0]
    change(dataset, -5, open=80, high=81, low=79, close=80)
    modified = run_equity_swing(dataset, config)["trades"][0]
    assert original == modified


def test_shared_cash_and_exposure() -> None:
    dataset, config, _ = fixture()
    setup_signal(dataset)
    dataset.instrument_keys["ZZZ"] = "second"
    dataset.candles["ZZZ"] = [
        b.model_copy(update={"instrument": "ZZZ"}) for b in dataset.candles["TEST"]
    ]
    report = run_equity_swing(dataset, config)
    assert report["maximum_simultaneous_open_trades"] == 2
    assert D(0) < report["maximum_total_open_risk"] <= 200
    config.capital = D(500)
    report = run_equity_swing(dataset, config)
    assert report["maximum_simultaneous_open_trades"] == 1
    assert report["skipped"][0]["symbol"] == "ZZZ"


def test_unadjusted_event_and_insufficient_history() -> None:
    dataset, config, days = fixture()
    setup_signal(dataset)
    change(dataset, -10, open=52, high=53, low=51, close=52)
    dataset.actions = [
        ActionBoundary(
            symbol="TEST", day=days[-10], kind="bonus", share_factor=D(2), source="synthetic test"
        )
    ]
    report = run_equity_swing(dataset, config)
    audit = report["adjustment_audit"][0]
    assert audit["before_close"] == 104
    assert audit["after_close"] == 52
    assert audit["diagnostic"] == "CONSISTENT_WITH_UNADJUSTED"
    assert report["suspect_gaps"]
    dataset.candles["TEST"] = dataset.candles["TEST"][-100:]
    report = run_equity_swing(dataset, config)
    assert report["per_stock"]["TEST"]["eligibility"] == "insufficient historical span"
    assert not report["trades"]


def test_gross_and_net_r_capital_and_skipped_signal_audit() -> None:
    dataset, config, _ = fixture()
    setup_signal(dataset)
    report = run_equity_swing(dataset, config)
    trade = report["trades"][0]
    assert D(trade["gross_r"]) == (D(trade["raw_exit"]) - D(trade["raw_entry"])) * trade[
        "quantity"
    ] / D(trade["planned_risk"])
    assert D(trade["net_r"]) < D(trade["gross_r"])
    assert report["maximum_capital_in_use"] > 0
    assert report["combined"]["average_gross_r"] > report["combined"]["average_net_r"]
    assert report["signal_audit"][0]["status"] == "ENTERED"


def test_current_brokerage_rate_and_conflicting_vendor_day() -> None:
    dataset, config, days = fixture()
    config.costs.brokerage_rate_bps = D(10)
    config.costs.brokerage_min = D(5)
    config.costs.brokerage_gst_rate = D("0.18")
    assert config.costs.brokerage(D(1000), True) == D("5.90")
    assert config.costs.brokerage(D(50000), True) == D("23.60")
    setup_signal(dataset)
    conflict = dataset.candles["TEST"][-10].model_copy(update={"close": D(103)})
    dataset.candles["TEST"].append(conflict)
    report = run_equity_swing(dataset, config)
    assert report["data_anomalies"][0]["reason"] == "conflicting duplicate"
    assert days[-10] in report["per_stock"]["TEST"]["missing_sessions"]
    assert report["invalid_trades"] == 1


@pytest.mark.asyncio
async def test_fetch_records_key_identity_and_never_substitutes_failures(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    dataset, _, _ = fixture()
    engine = SimpleNamespace(dispose=AsyncMock())
    monkeypatch.setattr(runner, "create_async_engine", lambda _: engine)
    factory = MagicMock()
    factory.return_value.return_value.__aenter__ = AsyncMock(return_value=object())
    factory.return_value.return_value.__aexit__ = AsyncMock(return_value=False)
    monkeypatch.setattr(runner, "async_sessionmaker", factory)
    monkeypatch.setattr(
        runner,
        "list_instruments",
        AsyncMock(
            return_value=[
                SimpleNamespace(symbol="TEST", market="INDIA", asset_class="EQUITY"),
                SimpleNamespace(symbol="UNMAPPED", market="INDIA", asset_class="EQUITY"),
            ]
        ),
    )
    real_client = httpx.AsyncClient

    def response(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            content=gzip.compress(
                json.dumps([{"instrument_key": "stock", "trading_symbol": "RENAMED"}]).encode()
            ),
        )

    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda **kw: real_client(**kw, transport=httpx.MockTransport(response)),
    )

    async def history(
        symbol: str, timeframe: Timeframe, start: date, end: date
    ) -> list[NormalizedCandle]:
        if symbol == "NIFTY":
            raise RuntimeError("test provider failure")
        return [b for b in dataset.candles[symbol] if start <= b.timestamp.date() <= end]

    provider = SimpleNamespace(get_historical_candles=history)
    monkeypatch.setattr(runner, "UpstoxMarketDataProvider", lambda **_: provider)
    settings = SimpleNamespace(
        data_mode="live",
        upstox_access_token=SecretStr("TEST_ONLY"),
        database_url="unused",
        live_disabled_symbols=set(),
        upstox_symbol_map=dataset.instrument_keys,
    )
    result = await runner.fetch_dataset(cast(Settings, settings), dataset.start, dataset.end)
    assert result.current_symbols["TEST"] == "RENAMED"
    assert "NIFTY" in result.fetch_errors
    assert "NIFTY" not in result.candles
    assert "UNMAPPED" in result.fetch_errors
    assert result.candles["TEST"]
    engine.dispose.assert_awaited_once()


def test_cli_replay_and_sanitized_error(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    dataset, config, _ = fixture()
    path = tmp_path / "input.json"
    save_dataset(path, dataset)
    config_path = tmp_path / "config.json"
    config_path.write_text(config.model_dump_json())
    monkeypatch.setattr(
        "sys.argv",
        [
            "research",
            "--dataset",
            str(path),
            "--config",
            str(config_path),
            "--output",
            str(tmp_path / "out"),
        ],
    )
    runner.cli()
    assert (tmp_path / "out/trades.csv").exists()

    def bad() -> None:
        raise ValueError("SECRET_TEST_ONLY")

    monkeypatch.setattr(runner, "main", bad)
    with pytest.raises(SystemExit) as exc:
        runner.cli()
    assert "SECRET_TEST_ONLY" not in str(exc.value)
