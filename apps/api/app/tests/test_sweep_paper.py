from datetime import date, datetime, timedelta
from decimal import Decimal as D
from typing import Any
from uuid import uuid4

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models.options import OptionQuoteSnapshot, SweepPaperLog
from app.services.orb_paper import session_time
from app.services.sweep_paper import SweepPaperState, advance, append, latest
from app.services.sweep_signal import SweepSignal, SweepSnapshot

DAY = date(2026, 12, 18)
T = session_time(DAY, 11, 0)
META = [
    dict(
        instrument_key="NSE_FO|123",
        instrument_type="CE",
        expiry="2026-12-22",
        strike_price=25000,
        lot_size=65,
    )
]


def state() -> SweepPaperState:
    return SweepPaperState(
        first_seen=T,
        snapshot=SweepSnapshot(
            session=DAY,
            evaluated_at=T,
            status="SIGNAL",
            reason="test",
            signal=SweepSignal(
                sweep_at=T - timedelta(minutes=5),
                confirmed_at=T,
                side="CE",
                reference_close=D(25000),
                structure_level=D(24990),
                atr=D(10),
                spot_stop=D(24990),
                spot_target=D(25015),
            ),
        ),
    )


def quote(
    at: datetime = T, bid: int = 100, ask: int = 101, key: str = "NSE_FO|123", size: int = 65
) -> OptionQuoteSnapshot:
    return OptionQuoteSnapshot(
        id=uuid4(),
        capture_id=uuid4(),
        observed_at=at,
        contract_key=key,
        expiry=date(2026, 12, 22),
        strike=D(25000),
        side="CE",
        spot=D(25000),
        bid=D(bid),
        ask=D(ask),
        bid_qty=size,
        ask_qty=size,
    )


def minute(at: datetime = T, high: int = 25016, low: int = 24995) -> dict[str, str]:
    return dict(timestamp=at.isoformat(), open="25000", high=str(high), low=str(low), close="25000")


def test_entry_exit_bid_ask_costs_and_immutable_input() -> None:
    initial = state()
    opened = advance(initial, [quote()], [], META, T)
    assert opened.units == 65 and opened.status == "OPEN" and initial.entry is None
    closed = advance(
        opened,
        [quote(T + timedelta(minutes=1), 110, 111)],
        [minute()],
        [],
        T + timedelta(minutes=1),
    )
    assert closed.status == "CLOSED" and closed.reason == "SPOT_TARGET"
    assert closed.gross_pnl == D(585) and closed.after_brokerage_pnl == D(545)
    assert closed.net_pnl is None and len(closed.checked_minutes) == 1
    assert advance(closed, [], [], [], T + timedelta(days=1)) == closed


@pytest.mark.parametrize("low,high", [(24980, 25020), (24980, 25001)])
def test_stop_wins_and_same_contract_only(low: int, high: int) -> None:
    opened = advance(state(), [quote()], [], META, T)
    result = advance(
        opened,
        [quote(T + timedelta(minutes=1), 90, 91, key="NSE_FO|other")],
        [minute(low=low, high=high)],
        [],
        T + timedelta(minutes=1),
    )
    assert result.reason == "SPOT_STOP" and result.status == "EXIT_PENDING"
    result = advance(result, [], [], [], T + timedelta(minutes=4))
    assert result.status == "UNRESOLVED" and result.gross_pnl is None


@pytest.mark.parametrize(
    "contracts,quotes,reason",
    [
        ([], [], "NO_VERIFIED_CONTRACT"),
        (META, [], "NO_USABLE_ENTRY_ASK"),
        (META, [quote(size=1)], "NO_USABLE_ENTRY_ASK"),
    ],
)
def test_skip_without_contract_or_liquidity(
    contracts: list[dict[str, Any]], quotes: list[OptionQuoteSnapshot], reason: str
) -> None:
    result = advance(state(), quotes, [], contracts, T + timedelta(minutes=3))
    assert result.status == "SKIPPED" and result.reason == reason


def test_late_discovery_cannot_retroactively_enter() -> None:
    s = state()
    s.first_seen = T + timedelta(minutes=5)
    assert advance(s, [quote()], [], META, s.first_seen).reason == "SIGNAL_OBSERVED_TOO_LATE"


def test_missing_minutes_never_invent_exit() -> None:
    opened = advance(state(), [quote()], [], META, T)
    result = advance(opened, [], [], [], T + timedelta(minutes=4))
    assert result.status == "UNRESOLVED" and result.reason == "MISSING_MINUTE"


def test_session_cutoff_no_overnight_fill() -> None:
    opened = advance(state(), [quote()], [], META, T)
    opened.checked_until = session_time(DAY, 15, 25)
    end = session_time(DAY, 15, 25)
    result = advance(opened, [quote(end, 105, 106)], [], [], end)
    assert result.status == "CLOSED" and result.reason == "SESSION_END"
    assert (
        advance(
            opened, [quote(end + timedelta(days=1), 105, 106)], [], [], end + timedelta(days=1)
        ).status
        == "UNRESOLVED"
    )


async def test_append_is_idempotent_and_concurrent_sequence_rejected(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async with session_factory() as session:
        s = state()
        assert await append(session, s, T, None)
        first = await latest(session, DAY)
        assert first is not None and not await append(session, s, T, first)
        changed = s.model_copy(update={"status": "SKIPPED"})
        assert await append(session, changed, T, first)
        assert not await append(session, changed, T, first)
        assert await session.scalar(select(func.count()).select_from(SweepPaperLog)) == 2
        stored = await session.scalar(select(SweepPaperLog).where(SweepPaperLog.sequence == 1))
        assert stored and stored.result["status"] == "PENDING"


async def test_recovery_preserves_previous_entry_and_marks_unresolved(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    from app.services.sweep_paper import expire_overdue

    async with session_factory() as session:
        opened = advance(state(), [quote()], [], META, T)
        await append(session, opened, T, None)
        assert await expire_overdue(session, T + timedelta(days=1), DAY + timedelta(days=1)) == 1
        assert await expire_overdue(session, T + timedelta(days=1), DAY + timedelta(days=1)) == 0
        row = await latest(session, DAY)
        assert row and row.result["status"] == "UNRESOLVED"
        assert row.result["entry"] == opened.entry and row.result["gross_pnl"] is None


async def test_provider_minutes_and_contract_metadata_use_mock_http() -> None:
    from datetime import UTC

    import httpx

    from app.providers.upstox import UpstoxMarketDataProvider

    now = datetime.now(UTC)

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v2/option/contract":
            assert request.url.params["instrument_key"] == "NSE_INDEX|Nifty 50"
            return httpx.Response(200, json={"data": META})
        assert request.url.path.endswith("/minutes/1")
        return httpx.Response(
            200,
            json={
                "data": {
                    "candles": [
                        [(now - timedelta(minutes=2)).isoformat(), 25000, 25010, 24995, 25005],
                        [now.isoformat(), 25000, 25010, 24995, 25005],
                    ]
                }
            },
        )

    async with httpx.AsyncClient(
        base_url="https://api.upstox.com", transport=httpx.MockTransport(handler)
    ) as client:
        provider = UpstoxMarketDataProvider(
            access_token="test-only",
            symbol_map={"NIFTY": "NSE_INDEX|Nifty 50"},
            timeout_seconds=2,
            quote_stale_after_seconds=15,
            client=client,
        )
        assert await provider.get_option_contracts() == META
        assert len(await provider.get_nifty_minutes()) == 1


async def test_worker_records_signal_then_entry_then_exit(
    session_factory: async_sessionmaker[AsyncSession], monkeypatch: pytest.MonkeyPatch
) -> None:
    from unittest.mock import AsyncMock

    from pydantic import SecretStr

    from app.core.config import Settings
    from app.workers import celery_app as worker

    settings = Settings(
        _env_file=None,
        data_mode="live",
        live_provider_enabled=True,
        live_provider_name="upstox",
        upstox_access_token=SecretStr("test-only"),
        upstox_symbol_map={"NIFTY": "NSE_INDEX|Nifty 50"},
    )
    monkeypatch.setattr(worker, "settings", settings)
    monkeypatch.setattr(worker, "SessionFactory", session_factory)
    snapshot = state().snapshot
    monkeypatch.setattr(worker, "load_sweep_snapshot", AsyncMock(return_value=snapshot))
    provider = AsyncMock()
    provider.get_option_contracts.return_value = META
    provider.get_nifty_minutes.return_value = [minute(T + timedelta(minutes=1))]
    monkeypatch.setattr(worker, "UpstoxMarketDataProvider", lambda **kwargs: provider)
    quotes = AsyncMock(return_value=[])
    monkeypatch.setattr(worker, "recorded_quotes", quotes)
    assert (await worker._journal_nifty_sweep(T))["status"] == "PENDING"
    quotes.return_value = [quote(T + timedelta(minutes=1))]
    assert (await worker._journal_nifty_sweep(T + timedelta(minutes=1)))["status"] == "OPEN"
    quotes.return_value = [quote(T + timedelta(minutes=2), 110, 111)]
    assert (await worker._journal_nifty_sweep(T + timedelta(minutes=2)))["status"] == "CLOSED"
    assert (await worker._journal_nifty_sweep(T + timedelta(minutes=3)))["saved"] is False
    async with session_factory() as session:
        rows = list(await session.scalars(select(SweepPaperLog).order_by(SweepPaperLog.sequence)))
        assert [r.result["status"] for r in rows] == ["PENDING", "PENDING", "OPEN", "CLOSED"]
        assert rows[-1].result["after_brokerage_pnl"] == "545"


def test_fills_cannot_precede_metadata_or_exit_observation() -> None:
    pending = advance(state(), [quote()], [], META, T + timedelta(seconds=30))
    assert pending.entry is None
    opened = advance(pending, [quote(T + timedelta(minutes=1))], [], [], T + timedelta(minutes=1))
    assert opened.status == "OPEN"
    waiting = advance(
        opened,
        [quote(T + timedelta(minutes=2), 110, 111)],
        [minute(T + timedelta(minutes=1))],
        [],
        T + timedelta(minutes=2, seconds=30),
    )
    assert waiting.status == "EXIT_PENDING" and waiting.exit is None
    closed = advance(
        waiting, [quote(T + timedelta(minutes=3), 109, 110)], [], [], T + timedelta(minutes=3)
    )
    assert closed.status == "CLOSED" and closed.gross_pnl == D(520)


def test_open_pnl_uses_recent_same_contract_bid_and_stale_mark_disappears() -> None:
    opened = advance(state(), [quote()], [], META, T)
    assert opened.unrealized_gross_pnl == D(-65)
    assert opened.unrealized_after_brokerage_pnl == D(-105)
    marked = advance(
        opened, [quote(T + timedelta(seconds=30), 105, 106)], [], [], T + timedelta(seconds=30)
    )
    assert marked.unrealized_gross_pnl == D(260)
    stale = advance(
        marked, [quote(T + timedelta(seconds=30), 105, 106)], [], [], T + timedelta(minutes=3)
    )
    assert stale.mark is None and stale.unrealized_gross_pnl is None
