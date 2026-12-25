"use client";

import { Panel, StatusBadge } from "@aurum/ui";
import { useMutation, useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { OptionResearchStatus } from "@/features/market/option-research-status";
import { SweepPaperPanel } from "@/features/market/sweep-paper-panel";
import { apiRequest } from "@/lib/api";
import { formatTimestamp } from "@/lib/format";

interface Strategy {
  id: string;
  name: string;
  status: string;
  description: string;
  data: string;
  backtest: boolean;
  paper: boolean;
  timeframes: ("5m" | "15m" | "30m" | "1D")[];
}

interface Trade {
  session: string;
  entry_at: string;
  direction: string;
  entry: string;
  stop: string;
  target: string;
  exit: string;
  exit_reason: string;
  after_cost_r: string;
  equity_r: string;
}

interface Backtest {
  timeframe: "5m" | "15m" | "30m" | "1D";
  variant: string;
  start: string;
  end: string;
  source: string;
  cost_points: string;
  complete_sessions: number;
  incomplete_sessions: number;
  weekdays_without_candles: number;
  average_r: string | null;
  total_r: string;
  win_rate: string | null;
  max_drawdown_r: string | null;
  median_r: string | null;
  profit_factor: string | null;
  winning_trades: number;
  losing_trades: number;
  max_consecutive_losses: number;
  target_hits: number;
  stop_hits: number;
  session_exits: number;
  unresolved_positions: number;
  trades: Trade[];
}

const marketDate = new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Kolkata", year: "numeric", month: "2-digit", day: "2-digit" });
const points = new Intl.NumberFormat("en-IN", { maximumFractionDigits: 2 });

function dateAgo(days: number) {
  return marketDate.format(new Date(Date.now() - days * 86_400_000));
}

function multiple(value: string | null) {
  return value === null ? "—" : `${Number(value).toFixed(2)} R`;
}

function exportTrades(result: Backtest, strategy: string) {
  const columns: (keyof Trade)[] = ["session", "entry_at", "direction", "entry", "stop", "target", "exit", "exit_reason", "after_cost_r", "equity_r"];
  const rows = [columns.join(","), ...result.trades.map((trade) => columns.map((key) => String(trade[key])).join(","))];
  const url = URL.createObjectURL(new Blob([rows.join("\r\n")], { type: "text/csv;charset=utf-8" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = `${strategy}-${result.start}-${result.end}-spot.csv`;
  link.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 1_000);
}

function BacktestPanel({ strategy }: { strategy: Strategy }) {
  const [start, setStart] = useState(() => dateAgo(strategy.id === "nifty-swing-breakout" ? 170 : 30));
  const [end, setEnd] = useState(() => dateAgo(1));
  const [cost, setCost] = useState("2");
  const [timeframe, setTimeframe] = useState<Strategy["timeframes"][number]>(strategy.id === "nifty-swing-breakout" ? "1D" : strategy.timeframes[0]);
  const test = useMutation({
    mutationFn: () => apiRequest<Backtest>(`/strategies/${strategy.id}/spot-backtest?${new URLSearchParams({ start, end, cost_points: cost, timeframe })}`),
  });
  const result = test.data;
  return (
    <Panel className="strategy-test">
      <div className="panel-heading"><h2>Spot backtest</h2><span>Upstox · NIFTY · {timeframe}</span></div>
      <div className="strategy-content">
        <form className="orb-paper-inputs" onSubmit={(event) => { event.preventDefault(); test.mutate(); }}>
          <label>Timeframe<select disabled={test.isPending} value={timeframe} onChange={(event) => { setTimeframe(event.target.value as typeof timeframe); test.reset(); }}>{strategy.timeframes.map((frame) => <option key={frame} value={frame}>{frame === "1D" ? "1D (daily)" : frame}</option>)}</select></label>
          <label>From date<input disabled={test.isPending} required type="date" min="2022-01-01" max={end || dateAgo(1)} value={start} onChange={(event) => { setStart(event.target.value); test.reset(); }} /></label>
          <label>To date<input disabled={test.isPending} required type="date" min={start || "2022-01-01"} max={dateAgo(1)} value={end} onChange={(event) => { setEnd(event.target.value); test.reset(); }} /></label>
          <label>Round-trip cost (index pts)<input disabled={test.isPending} required type="number" min="0" max="100" step="0.01" value={cost} onChange={(event) => { setCost(event.target.value); test.reset(); }} /></label>
          <button className="advanced-toggle" type="submit" disabled={test.isPending}>{test.isPending ? "Running…" : "Run spot backtest"}</button>
        </form>
        <p className="strategy-note">Up to 180 calendar days per run. 1R is the planned spot risk on each trade. {strategy.id === "nifty-orb" ? "Intraday opening range is the first 30 minutes; 1D runs a separate prior-session range breakout. Paper ORB still uses 5m. " : strategy.id === "nifty-sweep" ? "5m/1D use ATR14; 15m/30m use ATR5. " : "Swing signal always uses daily candles; selected timeframe controls execution. "}The final 30m bar is partial and is used for exits, not new signals. Option prices and ₹40 brokerage are separate.</p>
        {test.isError ? <p role="alert">{test.error.message}</p> : null}
        {result ? <section aria-label="Spot backtest results">
          <p>{result.start} to {result.end} · {result.source} · {points.format(Number(result.cost_points))} pts cost per trade</p>
          <p className="strategy-variant"><strong>Rule tested:</strong> {result.variant}</p>
          <dl className="strategy-metrics">
            <div><dt>Trades</dt><dd>{result.trades.length}</dd></div>
            <div><dt>Win rate</dt><dd>{result.win_rate === null ? "—" : `${(100 * Number(result.win_rate)).toFixed(1)}%`}</dd></div>
            <div><dt>Average per trade</dt><dd>{multiple(result.average_r)}</dd></div>
            <div><dt>Total after costs</dt><dd>{multiple(result.total_r)}</dd></div>
            <div><dt>Max drawdown</dt><dd>{multiple(result.max_drawdown_r)}</dd></div>
            <div><dt>Median per trade</dt><dd>{multiple(result.median_r)}</dd></div>
            <div><dt>Profit factor</dt><dd>{result.profit_factor === null ? "—" : Number(result.profit_factor).toFixed(2)}</dd></div>
            <div><dt>Longest loss run</dt><dd>{result.max_consecutive_losses}</dd></div>
          </dl>
          <details className="strategy-formula">
            <summary>How are these results calculated?</summary>
            <p>Risk = absolute difference between entry and stop, in NIFTY points. Net R = (directional exit movement − entered round-trip point cost) ÷ risk. UP uses exit − entry; DOWN uses entry − exit.</p>
            <p>Win rate = positive net R trades ÷ closed trades. Average = total net R ÷ closed trades. Median = middle net R after sorting. Total = sum of net R. Cumulative is that running sum after each trade.</p>
            <p>Max drawdown = largest fall from an earlier cumulative R peak, starting at zero. Profit factor = sum of positive net R ÷ absolute sum of negative net R. Loss run counts consecutive negative net R trades.</p>
            <p>These are spot research units. Index-point cost is separate from option brokerage in rupees; no option fill or live return is inferred.</p>
          </details>
          <p className="strategy-note">{result.complete_sessions} complete {result.timeframe === "1D" ? "daily bars" : "sessions"} · {result.incomplete_sessions} incomplete sessions skipped · {result.weekdays_without_candles} weekdays without candles, including holidays.{result.unresolved_positions ? ` ${result.unresolved_positions} open position excluded at range end.` : ""}</p>
          <p className="strategy-note">{result.winning_trades} winning / {result.losing_trades} losing trades · {result.target_hits} targets · {result.stop_hits} stops · {result.session_exits} time/session exits. Profit factor is unavailable when no losses occurred.</p>
          <p className="strategy-note">{result.trades.length < 30 ? "Small sample: this range alone cannot establish reliability. " : ""}This is a NIFTY spot direction test. It does not estimate option premiums, fills, taxes, or live profitability.</p>
          {result.trades.length ? <button className="advanced-toggle" type="button" onClick={() => exportTrades(result, strategy.id)}>Download trade CSV</button> : null}
          {result.trades.length ? <div className="strategy-table"><table>
            <caption>Simulated NIFTY spot trades after index-point costs</caption>
            <thead><tr><th scope="col">Entry time</th><th scope="col">Direction</th><th scope="col">Entry</th><th scope="col">Stop</th><th scope="col">Target</th><th scope="col">Exit</th><th scope="col">Result</th><th scope="col">Cumulative</th></tr></thead>
            <tbody>{result.trades.map((trade) => <tr key={trade.session}>
              <td>{result.timeframe === "1D" ? trade.session : formatTimestamp(trade.entry_at)}</td><td>{trade.direction}</td><td>{points.format(Number(trade.entry))}</td>
              <td>{points.format(Number(trade.stop))}</td><td>{points.format(Number(trade.target))}</td>
              <td>{points.format(Number(trade.exit))} · {trade.exit_reason}</td><td>{multiple(trade.after_cost_r)}</td><td>{multiple(trade.equity_r)}</td>
            </tr>)}</tbody>
          </table></div> : <p>{result.complete_sessions ? "No qualifying trades in this range." : "No complete sessions available in this range."}</p>}
        </section> : null}
      </div>
    </Panel>
  );
}

export function StrategyWorkspace() {
  const catalog = useQuery({ queryKey: ["strategy-catalog"], queryFn: () => apiRequest<Strategy[]>("/strategies") });
  const [selected, setSelected] = useState("nifty-orb");
  const strategy = catalog.data?.find((item) => item.id === selected);

  return <div className="command-center command-center--simple">
    <header className="page-header"><div><h1>Strategies</h1><p>Review strategy rules, test historical data and inspect paper results.</p></div></header>
    {catalog.isPending ? <p>Loading strategies…</p> : null}
    {catalog.isError ? <p role="alert">Strategy library unavailable.</p> : null}
    <nav className="strategy-library" aria-label="Strategy library">
      {catalog.data?.map((item) => <button key={item.id} type="button" aria-pressed={item.id === selected} onClick={() => setSelected(item.id)} className={`quote-card${item.id === selected ? " quote-card--active" : ""}`}>
        <strong>{item.name}</strong><StatusBadge tone={item.backtest ? "info" : "muted"}>{item.status}</StatusBadge>
      </button>)}
    </nav>
    {strategy ? <>
      <Panel className="strategy-test strategy-content"><h2>{strategy.name}</h2><p>{strategy.description}</p><p className="strategy-note">{strategy.data}</p></Panel>
      {strategy.backtest ? <BacktestPanel key={strategy.id} strategy={strategy} /> : null}
      {strategy.id === "nifty-sweep" ? <SweepPaperPanel /> : null}
      {strategy.paper ? <OptionResearchStatus /> : null}
    </> : null}
  </div>;
}
