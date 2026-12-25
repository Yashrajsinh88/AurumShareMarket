"use client";

import { Panel, StatusBadge } from "@aurum/ui";
import { useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";

import { apiRequest } from "@/lib/api";
import { formatPrice, formatTimestamp } from "@/lib/format";

interface Signal {
  side: "CE" | "PE";
  confirmed_at: string;
  reference_close: string;
  spot_stop: string;
  spot_target: string;
}

interface Snapshot {
  session: string;
  status: string;
  reason: string;
  signal: Signal | null;
  last_completed_at: string | null;
}

interface Fill { observed_at: string; price: string }

interface PaperState {
  snapshot: Snapshot;
  status: string;
  reason: string;
  contract: string | null;
  expiry: string | null;
  strike: string | null;
  units: number | null;
  entry: Fill | null;
  exit: Fill | null;
  mark: Fill | null;
  unrealized_after_brokerage_pnl: string | null;
  gross_pnl: string | null;
  after_brokerage_pnl: string | null;
  net_pnl: string | null;
  cost_note: string;
}

interface JournalEntry { sequence: number; recorded_at: string; result: PaperState }

const reasonLabels: Record<string, string> = {
  SIGNAL_OBSERVED_TOO_LATE: "Signal was recorded after the entry window",
  NO_VERIFIED_CONTRACT: "No matching contract with verified lot size",
  NO_USABLE_ENTRY_ASK: "No usable option ask within the entry window",
  MISSING_MINUTE: "Required NIFTY minute candle unavailable",
  INVALID_MINUTE: "NIFTY minute candle failed validation",
  WORKER_MISSED_SESSION_END: "Worker missed session end; exit could not be verified",
  DATA_GAP: "NIFTY candle data has a gap",
  SPOT_STOP: "Spot stop touched",
  SPOT_STOP_PARTIAL_ENTRY_BAR: "Spot stop touched during entry minute",
  SPOT_TARGET: "Spot target touched",
  SESSION_END: "Session ended at 15:25 IST",
  ASK_FILL: "Paper entry at recorded ask",
  WAITING_FOR_ENTRY: "Waiting for a usable option ask",
};

function reasonText(reason: string): string {
  const [base, suffix] = reason.split(":", 2);
  const label = reasonLabels[base] ?? base.replaceAll("_", " ").toLowerCase();
  return suffix === "NO_EXIT_BID" ? `${label}; no usable exit bid was recorded` : label;
}

function money(value: string | null | undefined): string {
  return value == null ? "Unavailable" : formatPrice(value, "INR");
}

export function latestSessions(entries: JournalEntry[]): JournalEntry[] {
  const seen = new Set<string>();
  return entries.filter((entry) => {
    const day = entry.result.snapshot.session;
    if (seen.has(day)) return false;
    seen.add(day);
    return true;
  });
}

function tone(status: string, pnl: string | null = null): "positive" | "warning" | "danger" | "info" {
  if (status === "CLOSED") return pnl === null ? "info" : Number(pnl) < 0 ? "danger" : Number(pnl) > 0 ? "positive" : "info";
  if (status === "SKIPPED" || status === "UNRESOLVED") return "warning";
  if (status === "OPEN" || status === "EXIT_PENDING") return "info";
  return "warning";
}

export function SweepPaperPanel() {
  const [clock, setClock] = useState(0);
  useEffect(() => {
    const update = () => setClock(Date.now());
    update();
    const timer = window.setInterval(update, 15_000);
    return () => window.clearInterval(timer);
  }, []);
  const journal = useQuery({
    queryKey: ["sweep-paper-history"],
    queryFn: () => apiRequest<JournalEntry[]>("/options/sweep-paper/history?limit=500"),
    refetchInterval: 15_000,
  });
  const signal = useQuery({
    queryKey: ["sweep-signal"],
    queryFn: () => apiRequest<Snapshot>("/options/sweep-signal"),
    refetchInterval: 30_000,
  });
  const sessions = latestSessions(journal.data ?? []);
  const current = signal.data;
  const today = current?.session;
  const todayEntry = sessions.find((entry) => entry.result.snapshot.session === today);

  return <Panel className="sweep-paper-panel">
    <div className="panel-heading panel-heading--compact">
      <div><span className="eyebrow">RESEARCH ONLY · NIFTY</span><h2>Sweep + CHOCH paper journal</h2></div>
      <StatusBadge tone={todayEntry ? tone(todayEntry.result.status, todayEntry.result.after_brokerage_pnl) : "warning"}>
        {todayEntry?.result.status ?? current?.status ?? "WAITING"}
      </StatusBadge>
    </div>
    <div className="strategy-content">
      <p className="strategy-note">Automatically recorded one-lot CE/PE paper trades from Upstox. Quotes use observed REST snapshots; exchange quote time is unverified. Prices and results below are historical observations.</p>
      {journal.isError ? <p role="alert">Paper journal unavailable. Check API and database health.</p> : null}
      {signal.isError ? <p role="alert">Current signal status unavailable.</p> : null}
      {journal.isPending || signal.isPending ? <p role="status">Loading Sweep journal…</p> : null}
      {current ? <div className="sweep-current" aria-label="Current Sweep signal">
        <strong>{current.session}: {todayEntry ? todayEntry.result.status : current.status}</strong>
        <span>{todayEntry ? reasonText(todayEntry.result.reason) : current.reason}</span>
        {current.signal ? <span>{current.signal.side} confirmed {formatTimestamp(current.signal.confirmed_at)} · Spot {current.signal.reference_close} pts · Stop {current.signal.spot_stop} · Target {current.signal.spot_target}</span> : null}
        {current.last_completed_at ? <small>Last completed candle {formatTimestamp(current.last_completed_at)}</small> : null}
      </div> : null}
      {!journal.isPending && !journal.isError && sessions.length === 0 ? <p>No automatic Sweep paper records yet. Trades appear after a confirmed signal during market hours.</p> : null}
      {sessions.length > 0 ? <div className="sweep-session-list" aria-label="Sweep paper sessions">{sessions.slice(0, 20).map((entry) => {
        const item = entry.result;
        const history = (journal.data ?? []).filter((row) => row.result.snapshot.session === item.snapshot.session).sort((a, b) => a.sequence - b.sequence);
        const markAge = item.mark ? clock - Date.parse(item.mark.observed_at) : Infinity;
        const recentMark = markAge >= 0 && markAge <= 120_000;
        return <article className="sweep-session" key={item.snapshot.session}>
          <div className="sweep-session-head">
            <strong>{item.snapshot.session}</strong>
            <StatusBadge tone={tone(item.status, item.after_brokerage_pnl)}>{item.status}</StatusBadge>
            <span>{item.status === "CLOSED" ? `After brokerage ${money(item.after_brokerage_pnl)}` : item.status === "OPEN" ? recentMark ? `Running after brokerage ${money(item.unrealized_after_brokerage_pnl)}` : "Running P&L unavailable: bid stale or missing" : reasonText(item.reason)}</span>
          </div>
          <div className="sweep-session-details">
            <span>Signal: {item.snapshot.signal ? `${item.snapshot.signal.side} · ${formatTimestamp(item.snapshot.signal.confirmed_at)}` : "Unavailable"}</span>
            <span>Contract: {item.strike && item.snapshot.signal ? `${item.strike} ${item.snapshot.signal.side} · ${item.units ?? "?"} units · expiry ${item.expiry}` : "Not selected"}</span>
            <span>Entry ask: {item.entry ? `${money(item.entry.price)} · ${formatTimestamp(item.entry.observed_at)}` : "No paper fill"}</span>
            <span>Exit bid: {item.exit ? `${money(item.exit.price)} · ${formatTimestamp(item.exit.observed_at)}` : "No paper fill"}</span>
            {item.status === "CLOSED" ? <span>Gross {money(item.gross_pnl)} · After ₹20 buy + ₹20 sell {money(item.after_brokerage_pnl)}</span> : null}
            {item.status === "OPEN" && recentMark ? <span>Last bid {money(item.mark?.price)} · {formatTimestamp(item.mark?.observed_at)}</span> : null}
            {(item.status === "SKIPPED" || item.status === "UNRESOLVED" || item.status === "EXIT_PENDING") ? <span>Reason: {reasonText(item.reason)}</span> : null}
          </div>
          <small>Recorded {formatTimestamp(entry.recorded_at)} · {item.cost_note}</small>
          <details><summary>Journal updates ({history.length})</summary><ol>{history.map((step) => <li key={`${item.snapshot.session}:${step.sequence}`}>{formatTimestamp(step.recorded_at)} · {step.result.status} · {reasonText(step.result.reason)}</li>)}</ol></details>
        </article>;
      })}</div> : null}
    </div>
  </Panel>;
}
