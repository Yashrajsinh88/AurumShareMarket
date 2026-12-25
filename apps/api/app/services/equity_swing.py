"""Deterministic, cash-constrained NSE delivery research. No broker execution."""

from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime
from decimal import Decimal
from itertools import pairwise
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.common import DataMode, DataQuality, Timeframe
from app.schemas.market_data import NormalizedCandle
from app.services.orb_paper import IST, atr_at

D = Decimal


class ResearchModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class DeliveryCosts(ResearchModel):
    # Flat charges include their GST. Bps are all remaining turnover taxes/levies.
    brokerage_buy: Decimal = Field(ge=0)
    brokerage_sell: Decimal = Field(ge=0)
    buy_tax_bps: Decimal = Field(ge=0, le=1000)
    sell_tax_bps: Decimal = Field(ge=0, le=1000)
    dp_sell: Decimal = Field(ge=0)
    slippage_bps: Decimal = Field(ge=0, lt=1000)
    brokerage_rate_bps: Decimal | None = Field(default=None, ge=0)
    brokerage_min: Decimal | None = Field(default=None, ge=0)
    brokerage_gst_rate: Decimal | None = Field(default=None, ge=0)

    def brokerage(self, turnover: Decimal, buy: bool) -> Decimal:
        flat = self.brokerage_buy if buy else self.brokerage_sell
        if self.brokerage_rate_bps is None:
            return flat
        if self.brokerage_min is None or self.brokerage_gst_rate is None:
            raise ValueError("Rate-based brokerage needs minimum and GST rate")
        return max(self.brokerage_min, min(flat, turnover * self.brokerage_rate_bps / 10000)) * (
            1 + self.brokerage_gst_rate
        )

    def buy(self, raw: Decimal, quantity: int) -> tuple[Decimal, Decimal]:
        fill = raw * (1 + self.slippage_bps / 10000)
        turnover = fill * quantity
        return fill, self.brokerage(turnover, True) + turnover * self.buy_tax_bps / 10000

    def sell(self, raw: Decimal, quantity: int) -> tuple[Decimal, Decimal]:
        fill = raw * (1 - self.slippage_bps / 10000)
        return fill, (
            self.brokerage(fill * quantity, False)
            + self.dp_sell
            + fill * quantity * self.sell_tax_bps / 10000
        )


class SwingConfig(ResearchModel):
    capital: Decimal = Field(gt=0)
    risk_amount: Decimal = Field(gt=0)
    costs: DeliveryCosts


class ActionBoundary(ResearchModel):
    symbol: str
    day: date
    kind: str
    share_factor: Decimal | None
    source: str


ACTION_BOUNDARIES = [
    ActionBoundary(
        symbol="RELIANCE",
        day=date(2023, 7, 20),
        kind="Jio Financial demerger",
        share_factor=None,
        source="https://www.ril.com/sites/default/files/2024-08/RIL_ANNUALREPORT_2023-24.pdf",
    ),
    ActionBoundary(
        symbol="RELIANCE",
        day=date(2024, 10, 28),
        kind="1:1 bonus",
        share_factor=D(2),
        source="https://www.ril.com/sites/default/files/2024-08/shareholdersreferencer.pdf",
    ),
    ActionBoundary(
        symbol="DRREDDY",
        day=date(2024, 10, 28),
        kind="1:5 split",
        share_factor=D(5),
        source="https://www.sec.gov/Archives/edgar/data/1135951/000157587224001060/drr0679_ex99-1.htm",
    ),
    ActionBoundary(
        symbol="HDFCBANK",
        day=date(2025, 8, 26),
        kind="1:1 bonus ex-date",
        share_factor=D(2),
        source="https://trendlyne.com/equity/corporate-actions/HDFCBANK/533/hdfc-bank-ltd/",
    ),
    ActionBoundary(
        symbol="TATAMOTORS",
        day=date(2025, 10, 14),
        kind="TMPV demerger",
        share_factor=None,
        source="https://www.nseindia.com/get-quotes/equity?symbol=TMPV",
    ),
]


class EquityDataset(ResearchModel):
    version: Literal[1] = 1
    fetched_at: datetime
    selection_date: date
    start: date
    end: date
    instrument_keys: dict[str, str]
    current_symbols: dict[str, str]
    candles: dict[str, list[NormalizedCandle]]
    fetch_errors: dict[str, str]
    actions: list[ActionBoundary]
    excluded_symbols: dict[str, str] = Field(default_factory=dict)


class EquityTrade(ResearchModel):
    symbol: str
    signal_day: date
    entry_day: date
    raw_entry: Decimal
    entry_fill: Decimal
    quantity: int
    atr: Decimal
    stop: Decimal
    target: Decimal
    planned_risk: Decimal
    entry_charges: Decimal
    status: Literal["OPEN", "CLOSED", "INVALID"] = "OPEN"
    exit_day: date | None = None
    raw_exit: Decimal | None = None
    exit_fill: Decimal | None = None
    exit_charges: Decimal | None = None
    reason: str | None = None
    net_pnl: Decimal | None = None
    net_r: Decimal | None = None
    gross_r: Decimal | None = None


def anniversary(day: date, years: int) -> date:
    try:
        return day.replace(year=day.year - years)
    except ValueError:
        return day.replace(year=day.year - years, day=28)


def daily_rows(
    symbol: str,
    candles: list[NormalizedCandle],
    as_of: datetime,
    anomalies: list[dict[str, object]] | None = None,
) -> dict[date, NormalizedCandle]:
    result: dict[date, NormalizedCandle] = {}
    conflicted: set[date] = set()
    if as_of.tzinfo is None:
        raise ValueError("Snapshot timestamp must include timezone")
    for bar in candles:
        day = bar.timestamp.astimezone(IST).date()
        if (
            bar.instrument != symbol
            or bar.source != "upstox"
            or bar.data_mode is not DataMode.LIVE
            or bar.quality is not DataQuality.VALID
            or bar.timeframe is not Timeframe.D1
        ):
            raise ValueError(f"Invalid provenance for {symbol}")
        if day >= as_of.astimezone(IST).date():
            raise ValueError(f"Unfinished daily candle for {symbol}")
        if day in result:
            if anomalies is None:
                raise ValueError(f"Duplicate daily candle for {symbol} on {day}")
            prior = result[day]
            identical = (prior.open, prior.high, prior.low, prior.close, prior.volume) == (
                bar.open,
                bar.high,
                bar.low,
                bar.close,
                bar.volume,
            )
            anomalies.append(
                {
                    "symbol": symbol,
                    "day": day,
                    "reason": "identical duplicate" if identical else "conflicting duplicate",
                }
            )
            if not identical:
                conflicted.add(day)
            continue
        result[day] = bar
    for day in conflicted:
        del result[day]
    return result


def action_audit(
    dataset: EquityDataset, rows: dict[str, dict[date, NormalizedCandle]]
) -> list[dict[str, object]]:
    audits: list[dict[str, object]] = []
    for action in dataset.actions:
        history = rows.get(action.symbol, {})
        calendar = rows.get("NIFTY", {})
        in_range = bool(calendar) and min(calendar) <= action.day <= max(calendar)
        before = (
            max((day for day in calendar if day < action.day), default=None) if in_range else None
        )
        after = (
            min((day for day in calendar if day >= action.day), default=None) if in_range else None
        )
        prior = history[before].close if before is not None and before in history else None
        following = history[after].close if after is not None and after in history else None
        ratio = following / prior if prior and following else None
        diagnostic = "MISSING_EVENT_CANDLES"
        if ratio is not None:
            diagnostic = "ADJUSTMENT_UNVERIFIED"
            if action.share_factor and abs(ratio - 1 / action.share_factor) < D("0.10"):
                diagnostic = "CONSISTENT_WITH_UNADJUSTED"
            elif abs(ratio - 1) < D("0.15"):
                diagnostic = "CONTINUITY_ONLY_NOT_ADJUSTMENT_PROOF"
        audits.append(
            {
                **action.model_dump(mode="json"),
                "before_day": before,
                "before_close": prior,
                "after_day": after,
                "after_close": following,
                "close_ratio": ratio,
                "diagnostic": diagnostic,
                "crossing_allowed": False,
            }
        )
    return audits


def metrics(trades: list[EquityTrade], combined: bool = False) -> dict[str, object]:
    closed = [t for t in trades if t.status == "CLOSED" and t.net_r is not None]
    ordered = sorted(closed, key=lambda t: (t.exit_day or date.min, t.symbol))
    returns = [t.net_r for t in ordered if t.net_r is not None]
    gross_returns = [t.gross_r for t in ordered if t.gross_r is not None]
    wins = sum((r for r in returns if r > 0), D(0))
    losses = -sum((r for r in returns if r < 0), D(0))
    cash_wins = sum((t.net_pnl or D(0) for t in closed if (t.net_pnl or D(0)) > 0), D(0))
    cash_losses = -sum((t.net_pnl or D(0) for t in closed if (t.net_pnl or D(0)) < 0), D(0))
    by_day: dict[date, Decimal] = defaultdict(Decimal)
    cash_by_day: dict[date, Decimal] = defaultdict(Decimal)
    for trade in ordered:
        if trade.exit_day and trade.net_r is not None:
            by_day[trade.exit_day] += trade.net_r
            cash_by_day[trade.exit_day] += trade.net_pnl or D(0)
    equity = peak = drawdown = D(0)
    for change in by_day.values():
        equity += change
        peak = max(peak, equity)
        drawdown = max(drawdown, peak - equity)
    cash_equity = cash_peak = cash_drawdown = D(0)
    for change in cash_by_day.values():
        cash_equity += change
        cash_peak = max(cash_peak, cash_equity)
        cash_drawdown = max(cash_drawdown, cash_peak - cash_equity)
    streak = longest = 0
    for value in returns:
        streak = streak + 1 if value < 0 else 0
        longest = max(longest, streak)
    return {
        "trades": len(closed),
        "win_rate": D(sum(r > 0 for r in returns)) / len(closed) if closed else None,
        "average_r": sum(returns, D(0)) / len(closed) if closed else None,
        "average_gross_r": sum(gross_returns, D(0)) / len(gross_returns) if gross_returns else None,
        "average_net_r": sum(returns, D(0)) / len(closed) if closed else None,
        "total_r": sum(returns, D(0)),
        "total_gross_r": sum(gross_returns, D(0)),
        "total_net_r": sum(returns, D(0)),
        "profit_factor": cash_wins / cash_losses if cash_losses else None,
        "profit_factor_r": wins / losses if losses else None,
        "max_drawdown_cash": cash_drawdown if closed else None,
        "max_drawdown_r": drawdown if closed else None,
        "longest_losing_streak": longest,
        "judgement": "too few to judge"
        if len(closed) < 30
        else "research only; no edge established",
        "net_pnl": sum((t.net_pnl or D(0) for t in closed), D(0)),
        "drawdown_basis": "closed trades only; same-day exits grouped",
        "streak_order": "exit date then symbol" if combined else "exit date",
    }


def run_equity_swing(dataset: EquityDataset, config: SwingConfig) -> dict[str, object]:
    if dataset.start > anniversary(dataset.end, 3):
        raise ValueError("At least three calendar years of research are required")
    if dataset.end >= dataset.fetched_at.astimezone(IST).date():
        raise ValueError("Research must end before the snapshot date")
    data_anomalies: list[dict[str, object]] = []
    rows = {
        s: daily_rows(s, bars, dataset.fetched_at, data_anomalies)
        for s, bars in dataset.candles.items()
    }
    calendar = sorted(day for day in rows.get("NIFTY", {}) if day <= dataset.end)
    study_days = [day for day in calendar if day >= dataset.start]
    if not study_days or len([day for day in calendar if day < dataset.start]) < 50:
        raise ValueError("NIFTY calendar requires study data and 50 warmup sessions")
    if (study_days[0] - dataset.start).days > 7:
        raise ValueError("NIFTY history does not cover the requested start")
    if (dataset.end - study_days[-1]).days > 7:
        raise ValueError("NIFTY history does not cover the requested end")
    symbols = sorted(s for s in dataset.instrument_keys if s != "NIFTY")
    insufficient = {s for s in symbols if not rows.get(s) or min(rows[s]) > study_days[0]}
    breaks: dict[str, set[date]] = {s: set() for s in symbols}
    for action in dataset.actions:
        if action.symbol in breaks:
            breaks[action.symbol].add(action.day)
    gaps: list[dict[str, object]] = []
    for symbol in symbols:
        history = rows.get(symbol, {})
        for before, after in pairwise(calendar):
            if before in history and after in history:
                change = history[after].open / history[before].close - 1
                if abs(change) >= D("0.25"):
                    gaps.append(
                        {
                            "symbol": symbol,
                            "day": after,
                            "previous_close": history[before].close,
                            "open": history[after].open,
                            "change": change,
                        }
                    )
    cash = config.capital
    trades: list[EquityTrade] = []
    active: dict[str, EquityTrade] = {}
    pending: dict[str, tuple[date, Decimal]] = {}
    invalid_symbols: set[str] = set()
    skipped: list[dict[str, object]] = []
    max_positions = 0
    max_risk = D(0)
    exposure: list[dict[str, object]] = []
    max_capital_in_use = D(0)
    signal_audit: list[dict[str, object]] = []

    def record_exposure(day: date) -> None:
        nonlocal max_positions, max_risk, max_capital_in_use
        unresolved = [t for t in trades if t.status in {"OPEN", "INVALID"}]
        risk = sum((t.planned_risk for t in unresolved), D(0))
        max_positions = max(max_positions, len(unresolved))
        max_risk = max(max_risk, risk)
        invested = sum((t.entry_fill * t.quantity + t.entry_charges for t in unresolved), D(0))
        max_capital_in_use = max(max_capital_in_use, invested)
        exposure.append(
            {
                "day": day,
                "open_trades": len(unresolved),
                "open_risk": risk,
                "capital_in_use": invested,
            }
        )

    for index, day in enumerate(calendar):
        if day < dataset.start:
            continue
        # Entries use cash available before any same-session exit, conservatively.
        for symbol, (signal_day, atr) in sorted(pending.items()):
            history = rows.get(symbol, {})
            if day not in history or any(signal_day < b <= day for b in breaks[symbol]):
                skipped.append({"symbol": symbol, "day": day, "reason": "entry data gap/action"})
                signal_audit.append(
                    {
                        "symbol": symbol,
                        "signal_day": signal_day,
                        "status": "SKIPPED",
                        "reason": "entry data gap/action",
                    }
                )
                continue
            raw = history[day].open
            unit_risk = 2 * atr
            fill, _ = config.costs.buy(raw, 1)
            unit_cash = fill * (1 + config.costs.buy_tax_bps / 10000)
            affordable = max(0, int(cash / unit_cash))
            while affordable > 0:
                _, test_charges = config.costs.buy(raw, affordable)
                if fill * affordable + test_charges <= cash:
                    break
                affordable -= 1
            quantity = min(int(config.risk_amount / unit_risk), affordable)
            if quantity <= 0:
                skipped.append({"symbol": symbol, "day": day, "reason": "quantity is 0"})
                signal_audit.append(
                    {
                        "symbol": symbol,
                        "signal_day": signal_day,
                        "status": "SKIPPED",
                        "reason": "quantity is 0",
                    }
                )
                continue
            fill, charges = config.costs.buy(raw, quantity)
            trade = EquityTrade(
                symbol=symbol,
                signal_day=signal_day,
                entry_day=day,
                raw_entry=raw,
                entry_fill=fill,
                quantity=quantity,
                atr=atr,
                stop=raw - unit_risk,
                target=raw + 3 * atr,
                planned_risk=unit_risk * quantity,
                entry_charges=charges,
            )
            cash -= fill * quantity + charges
            active[symbol] = trade
            trades.append(trade)
            signal_audit.append(
                {"symbol": symbol, "signal_day": signal_day, "status": "ENTERED", "entry_day": day}
            )
        pending = {}
        record_exposure(day)
        for symbol, trade in list(active.items()):
            history = rows.get(symbol, {})
            if day not in history or any(trade.entry_day < b <= day for b in breaks[symbol]):
                trade.status, trade.reason = (
                    "INVALID",
                    f"Missing candle or action boundary on {day}",
                )
                invalid_symbols.add(symbol)
                del active[symbol]
                continue  # Capital stays locked; no fabricated liquidation.
            bar = history[day]
            held = index - calendar.index(trade.entry_day) + 1
            outcome: tuple[Decimal, str] | None = None
            if bar.open <= trade.stop:
                outcome = bar.open, "Gap stop"
            elif bar.open >= trade.target:
                outcome = trade.target, "Target at open"
            elif bar.low <= trade.stop:
                outcome = trade.stop, "Stop"
            elif bar.high >= trade.target:
                outcome = trade.target, "Target"
            elif held == 10:
                outcome = bar.close, "Tenth session close"
            if outcome is not None:
                raw_exit, reason = outcome
                fill, charges = config.costs.sell(raw_exit, trade.quantity)
                trade.status, trade.exit_day, trade.reason = "CLOSED", day, reason
                trade.raw_exit, trade.exit_fill, trade.exit_charges = raw_exit, fill, charges
                trade.net_pnl = (
                    (fill - trade.entry_fill) * trade.quantity - trade.entry_charges - charges
                )
                trade.net_r = trade.net_pnl / trade.planned_risk
                trade.gross_r = (raw_exit - trade.raw_entry) * trade.quantity / trade.planned_risk
                cash += fill * trade.quantity - charges
                del active[symbol]
        for symbol in symbols:
            if symbol in invalid_symbols or symbol in insufficient or index < 49:
                continue
            history = rows.get(symbol, {})
            window = calendar[index - 49 : index + 1]
            if any(d not in history for d in window):
                continue
            if any(window[0] < b <= day for b in breaks[symbol]):
                continue
            bars = [history[d] for d in window]
            closes = [b.close for b in bars]
            if (
                bars[-1].close > max(b.high for b in bars[-21:-1])
                and sum(closes[-20:]) / 20 > sum(closes) / 50
            ):
                atr = atr_at(bars, 49)
                if atr > 0 and bars[-1].close > 0:
                    if symbol in active:
                        signal_audit.append(
                            {
                                "symbol": symbol,
                                "signal_day": day,
                                "status": "SKIPPED",
                                "reason": "trade already open",
                            }
                        )
                    else:
                        pending[symbol] = day, atr
    cutoff = anniversary(dataset.end, 1)
    for symbol, (signal_day, _) in pending.items():
        skipped.append(
            {
                "symbol": symbol,
                "day": signal_day,
                "reason": "No next-session candle within research period",
            }
        )
        signal_audit.append(
            {
                "symbol": symbol,
                "signal_day": signal_day,
                "status": "SKIPPED",
                "reason": "No next session in period",
            }
        )
    per_stock = {}
    for symbol in symbols:
        stock_trades = [t for t in trades if t.symbol == symbol]
        history = rows.get(symbol, {})
        per_stock[symbol] = {
            "eligibility": "insufficient historical span" if symbol in insufficient else "research",
            "full_period": metrics(stock_trades),
            "latest_12_months": metrics([t for t in stock_trades if t.entry_day > cutoff]),
            "missing_sessions": [d for d in study_days if d not in history],
            "three_year_span": bool(history)
            and min(history) <= study_days[0]
            and max(history) >= study_days[-1],
            "outside_nifty_calendar": sorted(set(history) - set(calendar)),
            "signals_entered": sum(
                item["symbol"] == symbol and item["status"] == "ENTERED" for item in signal_audit
            ),
            "signals_skipped": sum(
                item["symbol"] == symbol and item["status"] == "SKIPPED" for item in signal_audit
            ),
            "invalid_trades": sum(t.status == "INVALID" for t in stock_trades),
        }
    first, last = rows["NIFTY"][study_days[0]], rows["NIFTY"][study_days[-1]]
    recent_days = [day for day in study_days if day > cutoff]
    recent_first = rows["NIFTY"][recent_days[0]]
    return {
        "engine_version": "equity-swing-1",
        "config": config.model_dump(mode="json"),
        "start": dataset.start,
        "end": dataset.end,
        "latest_12_months_entry_after": cutoff,
        "per_stock": per_stock,
        "combined": metrics(trades, True),
        "combined_latest_12_months": metrics([t for t in trades if t.entry_day > cutoff], True),
        "latest_period_is_out_of_sample": False,
        "trades": [t.model_dump(mode="json") for t in trades],
        "skipped": skipped,
        "signal_audit": signal_audit,
        "open_trades": sum(t.status == "OPEN" for t in trades),
        "invalid_trades": sum(t.status == "INVALID" for t in trades),
        "maximum_simultaneous_open_trades": max_positions,
        "maximum_total_open_risk": max_risk,
        "maximum_capital_in_use": max_capital_in_use,
        "exposure": exposure,
        "remaining_cash": cash,
        "nifty_buy_hold": {
            "entry_day": study_days[0],
            "exit_day": study_days[-1],
            "entry_open": first.open,
            "exit_close": last.close,
            "gross_price_return": last.close / first.open - 1,
            "basis": "price index, excludes dividends and costs; not executable",
        },
        "nifty_buy_hold_latest_12_months": {
            "entry_day": recent_days[0],
            "exit_day": study_days[-1],
            "entry_open": recent_first.open,
            "exit_close": last.close,
            "gross_price_return": last.close / recent_first.open - 1,
            "basis": "price index, excludes dividends and costs; not executable",
        },
        "adjustment_audit": action_audit(dataset, rows),
        "suspect_gaps": gaps,
        "fetch_errors": dataset.fetch_errors,
        "data_anomalies": data_anomalies,
        "excluded_symbols": dataset.excluded_symbols,
        "limitations": [
            f"Stock list selected on {dataset.selection_date}: selection/survivorship bias.",
            "Adjustment unverified; known action crossings prohibited; suspect gaps reported.",
            "NIFTY dates define sessions; absent dates cannot prove exchange closure.",
            "Combined R sums trade R; simultaneous entries use cash alphabetically.",
            "Drawdown uses closed trades only. Open/invalid trades excluded from statistics.",
            "Invalid trade capital stays locked; exposure includes unresolved invalid positions.",
            "ATR14 is the arithmetic mean of 14 true ranges, not Wilder smoothing.",
            "Risk budget is fixed from starting capital; costs and gaps can exceed it.",
            "Latest 12 months are a reporting cohort, not an independently proven holdout.",
        ],
    }
