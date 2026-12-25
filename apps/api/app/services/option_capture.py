from __future__ import annotations

import uuid
from collections.abc import Mapping
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models.options import OptionChainCapture, OptionQuoteSnapshot
from app.providers.upstox import UpstoxMarketDataProvider

IST = ZoneInfo("Asia/Kolkata")


def _number(value: object, *, positive: bool = False) -> Decimal:
    try:
        result = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise ValueError("Invalid option-chain number") from exc
    if not result.is_finite() or (positive and result <= 0) or (not positive and result < 0):
        raise ValueError("Invalid option-chain number")
    return result


def _quantity(value: object) -> int:
    number = _number(value)
    if number != number.to_integral_value() or number > 2_147_483_647:
        raise ValueError("Invalid option-chain quantity")
    return int(number)


def _optional_number(value: object) -> Decimal | None:
    return None if value is None else _number(value)


def _optional_signed_number(value: object) -> Decimal | None:
    if value is None:
        return None
    try:
        result = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise ValueError("Invalid option delta") from exc
    if not result.is_finite() or abs(result) > 1:
        raise ValueError("Invalid option delta")
    return result


def _optional_quantity(value: object) -> int | None:
    return None if value is None else _quantity(value)


def _mapping(value: object) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise ValueError("Invalid option-chain object")
    return value


class OptionChainRecorder:
    """Capture observed option quotes; vendor REST chain has no per-quote timestamp."""

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        provider: UpstoxMarketDataProvider,
        *,
        strikes_each_side: int = 15,
    ) -> None:
        self._session_factory = session_factory
        self._provider = provider
        self._strikes_each_side = strikes_each_side

    async def capture(self, now: datetime | None = None) -> dict[str, int | str]:
        current = (now or datetime.now(UTC)).astimezone(IST)
        if current.weekday() >= 5 or not (9, 15) <= (
            current.hour,
            current.minute,
        ) < (15, 30):
            return {"status": "skipped", "reason": "outside_research_session"}
        if not await self._provider.nse_fo_is_open():
            return {"status": "skipped", "reason": "nse_fo_closed"}

        rows, observed_at = await self._provider.get_option_chain("NIFTY", on_date=current.date())
        if not rows:
            raise ValueError("Upstox returned an empty NIFTY option chain")
        first = _mapping(rows[0])
        underlying_key = str(first.get("underlying_key", ""))
        if underlying_key != self._provider.configured_instrument_key("NIFTY"):
            raise ValueError("Option chain underlying does not match configured NIFTY")
        expiry = date.fromisoformat(str(first.get("expiry", "")))
        if expiry < current.date():
            raise ValueError("Option chain expiry is already past")
        spot = _number(first.get("underlying_spot_price"), positive=True)
        strikes = sorted(
            {_number(_mapping(row).get("strike_price"), positive=True) for row in rows}
        )
        nearest = min(range(len(strikes)), key=lambda index: abs(strikes[index] - spot))
        selected = set(
            strikes[
                max(0, nearest - self._strikes_each_side) : nearest + self._strikes_each_side + 1
            ]
        )

        capture_id = uuid.uuid4()
        snapshots: list[OptionQuoteSnapshot] = []
        skipped = 0
        seen: set[str] = set()
        for raw in rows:
            row = _mapping(raw)
            if (
                row.get("underlying_key") != underlying_key
                or date.fromisoformat(str(row.get("expiry", ""))) != expiry
            ):
                raise ValueError("Mixed underlying or expiry in option chain")
            strike = _number(row.get("strike_price"), positive=True)
            if strike not in selected:
                continue
            row_spot = _number(row.get("underlying_spot_price"), positive=True)
            for side, field in (("CE", "call_options"), ("PE", "put_options")):
                option = _mapping(row.get(field))
                key = str(option.get("instrument_key", ""))
                if not key.startswith("NSE_FO|") or key in seen:
                    raise ValueError("Invalid or duplicate option contract key")
                seen.add(key)
                market = _mapping(option.get("market_data"))
                try:
                    bid = _number(market.get("bid_price"), positive=True)
                    ask = _number(market.get("ask_price"), positive=True)
                    bid_qty = _quantity(market.get("bid_qty"))
                    ask_qty = _quantity(market.get("ask_qty"))
                    if bid > ask or bid_qty == 0 or ask_qty == 0:
                        raise ValueError("Unusable option quote")
                except ValueError:
                    skipped += 1
                    continue
                greeks = _mapping(option.get("option_greeks") or {})
                delta = _optional_signed_number(greeks.get("delta"))
                if delta is not None and delta > 1:
                    raise ValueError("Invalid option delta")
                snapshots.append(
                    OptionQuoteSnapshot(
                        id=uuid.uuid4(),
                        capture_id=capture_id,
                        contract_key=key,
                        observed_at=observed_at,
                        expiry=expiry,
                        strike=strike,
                        side=side,
                        spot=row_spot,
                        bid=bid,
                        ask=ask,
                        bid_qty=bid_qty,
                        ask_qty=ask_qty,
                        ltp=_optional_number(market.get("ltp")),
                        volume=_optional_quantity(market.get("volume")),
                        oi=_optional_quantity(market.get("oi")),
                        delta=delta,
                        iv=_optional_number(greeks.get("iv")),
                    )
                )
        if not snapshots:
            raise ValueError("NIFTY option chain had no usable bid/ask quotes")
        capture = OptionChainCapture(
            id=capture_id,
            symbol="NIFTY",
            underlying_key=underlying_key,
            expiry=expiry,
            observed_at=observed_at,
            source="upstox",
            quote_time_status="UNVERIFIED",
            contracts_saved=len(snapshots),
            contracts_skipped=skipped,
        )
        async with self._session_factory() as session:
            session.add(capture)
            session.add_all(snapshots)
            await session.commit()
        return {
            "status": "captured",
            "contracts_saved": len(snapshots),
            "contracts_skipped": skipped,
            "expiry": expiry.isoformat(),
        }
