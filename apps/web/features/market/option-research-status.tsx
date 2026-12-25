"use client";

import { Panel } from "@aurum/ui";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { apiRequest } from "@/lib/api";
import { formatPrice, formatTimestamp } from "@/lib/format";

interface CaptureStatus {
  status: "DISABLED" | "NO_SNAPSHOTS" | "RECENT" | "STALE";
  source: string;
  observed_at?: string;
  expiry?: string;
  contracts_saved?: number;
}

const captureLabels: Record<CaptureStatus["status"], string> = {
  DISABLED: "Option recorder is disabled",
  NO_SNAPSHOTS: "Waiting for the first market-session snapshot",
  RECENT: "Recent option snapshot received",
  STALE: "Last option snapshot is historical",
};

interface PaperFill { observed_at: string; price: string }
interface PaperResult {
  session: string;
  status: string;
  range_high: string | null;
  range_low: string | null;
  signal_at: string | null;
  side: string | null;
  strike: string | null;
  expiry: string | null;
  entry: PaperFill | null;
  exit: PaperFill | null;
  exit_reason: string | null;
  gross_pnl: string | null;
  net_pnl: string | null;
  units: number;
}

const paperLabels: Record<string, string> = {
  NO_SESSION_DATA: "No session data yet",
  WAITING_FOR_OPENING_RANGE: "Waiting for the opening range",
  MISSING_OPENING_CANDLES: "Opening candles unavailable",
  WATCHING_BREAKOUT: "Watching for a breakout",
  NO_SIGNAL: "No qualifying breakout",
  CANDLE_GAP: "Insufficient continuous candle data",
  WAITING_FOR_ENTRY_QUOTE: "Waiting for a qualifying entry quote",
  SKIPPED_NO_ENTRY_QUOTE: "Skipped: no usable ask within the entry window",
  SKIPPED_NO_SESSION_SNAPSHOTS: "Skipped: no option snapshots recorded for this session",
  OPEN: "Paper position open",
  OPEN_CANDLE_GAP: "Exit unresolved: missing candles",
  WAITING_FOR_EXIT_QUOTE: "Waiting for a qualifying exit bid",
  UNRESOLVED_NO_EXIT_QUOTE: "Exit unresolved: no usable bid within the exit window",
  CLOSED: "Paper trade closed",
};

const defaultRoundTripBrokerage = "40";

export function OptionResearchStatus() {
  const [units, setUnits] = useState("1");
  const [cost, setCost] = useState(defaultRoundTripBrokerage);
  const [session, setSession] = useState("");
  const [params, setParams] = useState(`round_trip_cost=${defaultRoundTripBrokerage}`);
  const query = useQuery({
    queryKey: ["option-capture-status"],
    queryFn: () => apiRequest<CaptureStatus>("/options/capture-status"),
    refetchInterval: 60_000,
  });
  const capture = query.isSuccess ? query.data : undefined;
  const label = capture ? captureLabels[capture.status] : query.isPending ? "Checking option recorder…" : "Recorder status unavailable";
  const paper = useQuery({
    queryKey: ["orb-paper", params],
    queryFn: () => apiRequest<PaperResult>(`/options/orb-paper${params ? `?${params}` : ""}`),
    refetchInterval: 60_000,
  });
  const result = paper.isSuccess ? paper.data : undefined;
  const history = useQuery({
    queryKey: ["orb-paper-history"],
    queryFn: () => apiRequest<{ recorded_at: string; result: PaperResult }[]>("/options/orb-paper/history"),
    refetchInterval: 60_000,
  });
  const review = useQuery({
    queryKey: ["orb-paper-review"],
    queryFn: () => apiRequest<{ recorded_at: string; result: PaperResult }[]>("/options/orb-paper/review"),
    refetchInterval: 60_000,
  });
  const closed = review.data?.filter(({ result: item }) => item.status === "CLOSED" && item.net_pnl !== null) ?? [];
  const netTotal = closed.reduce((sum, { result: item }) => sum + Number(item.net_pnl), 0);

  return (
    <Panel className="option-research-status">
      <div className="panel-heading panel-heading--compact"><h2>NIFTY ORB paper research</h2></div>
      <div className="chart-overlay-status">
        <strong>{label}</strong>
        {capture?.observed_at ? <p>{capture.source} · Received {formatTimestamp(capture.observed_at)} · Expiry {capture.expiry} · {capture.contracts_saved} contracts</p> : null}
        <p>Simulated fills use recorded asks and bids. Exchange quote time is unverified.</p>
        <details>
          <summary>How does the ORB paper test work?</summary>
          <p>Opening Range Breakout uses NIFTY’s first six 5-minute candles, from 09:15 to 09:45 IST. After the strategy has enough candles for its risk check, a qualifying close above the range selects a call, and below it selects a put.</p>
          <p>The replay looks for a recorded ask near the signal and a later bid on the same contract when the spot stop, target, or session cutoff triggers. Gross P&amp;L uses the selected units. Enter total round-trip costs to calculate net P&amp;L.</p>
          <p>Choose a recorded session to replay it. Spot backtests can use historical NIFTY candles. Option P&amp;L requires bid and ask snapshots for that session.</p>
        </details>
        <form className="orb-paper-inputs" onSubmit={(event) => {
          event.preventDefault();
          const next = new URLSearchParams({ units });
          if (session) next.set("day", session);
          if (cost !== "") next.set("round_trip_cost", cost);
          setParams(next.toString());
        }}>
          <label>Session <input type="date" value={session} onChange={(event) => setSession(event.target.value)} /></label>
          <label>Option units <input required type="number" min="1" max="10000" step="1" value={units} onChange={(event) => setUnits(event.target.value)} /></label>
          <label>Round-trip costs (₹) <input type="number" min="0" max="100000" step="0.01" value={cost} onChange={(event) => setCost(event.target.value)} /></label>
          <button type="submit" className="advanced-toggle">Apply</button>
        </form>
        <p>Default brokerage is ₹20 for entry and ₹20 for exit. Enter the combined amount here if your contract note includes additional charges.</p>
        {result ? <div aria-live="polite" className="orb-paper-result">
          <strong>{result.session} · {paperLabels[result.status] ?? result.status} · {result.units} unit(s)</strong>
          {result.range_high && result.range_low ? <p>Opening range {Number(result.range_low).toFixed(2)}–{Number(result.range_high).toFixed(2)} pts</p> : null}
          {result.signal_at ? <p>{result.side} breakout · {formatTimestamp(result.signal_at)}</p> : null}
          {result.entry ? <p>{result.strike ? Number(result.strike) : null} {result.side} · Expiry {result.expiry} · Entry ask {formatPrice(result.entry.price, "INR")} · {formatTimestamp(result.entry.observed_at)}</p> : null}
          {result.exit_reason ? <p>Exit trigger {result.exit_reason.replaceAll("_", " ").toLowerCase()}</p> : null}
          {result.exit ? <p>Exit bid {formatPrice(result.exit.price, "INR")} · {formatTimestamp(result.exit.observed_at)}</p> : null}
          {result.gross_pnl !== null ? <p>Gross P&amp;L {formatPrice(result.gross_pnl, "INR")} · {result.net_pnl !== null ? `Net P&L ${formatPrice(result.net_pnl, "INR")}` : "Enter round-trip costs to calculate net P&L"}</p> : null}
        </div> : <p role="status">{paper.isPending ? "Loading paper replay…" : "Paper replay unavailable. Check the session and inputs."}</p>}
        <section className="orb-paper-review" aria-label="Paper trade review">
          <h3>Paper trade review</h3>
          <p>Latest saved state for each session. These are simulated bid/ask fills, with unverified exchange quote time.</p>
          {review.isError ? <p role="alert">Saved paper review unavailable.</p> : review.isPending ? <p>Loading saved sessions…</p> : review.data.length === 0 ? <p>No saved market-session results yet. The recorder must capture real options data during market hours.</p> : <>
            <div className="paper-review-metrics">
              <div><span>Sessions reviewed</span><strong>{review.data.length}</strong></div>
              <div><span>Closed paper trades</span><strong>{closed.length}</strong></div>
              <div><span>Net on closed trades</span><strong>{formatPrice(netTotal, "INR")}</strong></div>
            </div>
            <p className="strategy-note">Summary covers the latest {review.data.length} saved sessions (up to 60), using server quantity and round-trip cost. Skipped and unresolved sessions are excluded from net P&amp;L.</p>
            <div className="strategy-table"><table>
              <caption>Latest recorded outcome per session</caption>
              <thead><tr><th scope="col">Session</th><th scope="col">Outcome</th><th scope="col">Contract</th><th scope="col">Entry / exit</th><th scope="col">Net</th></tr></thead>
              <tbody>{review.data.map(({ recorded_at, result: item }) => <tr key={item.session}>
                <td>{item.session}<small>Saved {formatTimestamp(recorded_at)}</small></td>
                <td>{paperLabels[item.status] ?? item.status}{item.exit_reason ? ` · ${item.exit_reason.replaceAll("_", " ").toLowerCase()}` : ""}</td>
                <td>{item.strike ? `${Number(item.strike)} ${item.side} · ${item.units} unit(s)` : "—"}</td>
                <td>{item.entry ? formatPrice(item.entry.price, "INR") : "—"} / {item.exit ? formatPrice(item.exit.price, "INR") : "—"}</td>
                <td>{item.net_pnl !== null ? formatPrice(item.net_pnl, "INR") : "—"}</td>
              </tr>)}</tbody>
            </table></div>
          </>}
        </section>
        <details className="orb-paper-result">
          <summary>Automatic paper history</summary>
          <p>Saved research updates use the server’s paper quantity and costs. The form above runs a separate replay.</p>
          {history.isError ? <p>History unavailable.</p> : history.isPending ? <p>Loading history…</p> : history.data.length === 0 ? <p>No automatic updates recorded yet.</p> : (
            <ol>
              {history.data.map(({ recorded_at, result: item }) => <li key={`${item.session}:${recorded_at}`}>
                <strong>{formatTimestamp(recorded_at)} · {paperLabels[item.status] ?? item.status}</strong>
                {item.signal_at ? ` · ${item.side} ${formatTimestamp(item.signal_at)}` : ""}
                {item.strike ? ` · Strike ${Number(item.strike)} · ${item.units} unit(s)` : ""}
                {item.entry ? ` · Ask ${formatPrice(item.entry.price, "INR")}` : ""}
                {item.exit ? ` · Bid ${formatPrice(item.exit.price, "INR")}` : ""}
                {item.net_pnl !== null ? ` · Net ${formatPrice(item.net_pnl, "INR")}` : ""}
              </li>)}
            </ol>
          )}
        </details>
      </div>
    </Panel>
  );
}
