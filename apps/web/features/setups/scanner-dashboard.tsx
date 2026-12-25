"use client";

import type {
  MarketEvent,
  SetupCandidate,
  SetupMarket,
  SetupScanFeed,
  SetupScanSummary,
  SetupStatus,
} from "@aurum/shared-types";
import { Panel, StatusBadge } from "@aurum/ui";
import { CircleAlert, Radar, ShieldCheck, SlidersHorizontal } from "lucide-react";
import { useCallback, useMemo, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";

import { SetupCandidateDetail, SetupScannerTable } from "@/components/setup-panels";
import { useMarketStream, type ConnectionState } from "@/hooks/use-market-stream";
import { apiRequest } from "@/lib/api";
import { formatTimestamp } from "@/lib/format";

type MarketFilter = "ALL" | SetupMarket;
type StatusFilter = "ALL" | SetupStatus;

interface StockOpportunity {
  symbol: string;
  name: string;
  price: string;
  quote_time: string;
  source: string;
  status: "CURRENT" | "LAST RECORDED";
  previous_high: string;
  previous_low: string;
  break_state: string;
  atr14_pct: string | null;
  ten_session_low: string | null;
  ten_session_high: string | null;
  range_samples: number;
  data_note: string;
}

interface OpportunityBoard {
  as_of: string;
  data_mode: "live" | "demo";
  coverage: string;
  news_status: string;
  stocks: StockOpportunity[];
  unavailable: string[];
}

const MARKET_FILTERS: MarketFilter[] = ["ALL", "GOLD", "INDIA"];
const STATUS_FILTERS: StatusFilter[] = ["ALL", "READY", "FORMING", "WAIT", "INVALIDATED", "EXPIRED"];

function connectionTone(state: ConnectionState): "positive" | "warning" | "danger" {
  if (state === "connected") return "positive";
  if (state === "connecting" || state === "reconnecting") return "warning";
  return "danger";
}

export function SetupScannerDashboard() {
  const [market, setMarket] = useState<MarketFilter>("INDIA");
  const [status, setStatus] = useState<StatusFilter>("ALL");
  const [minimumQuality, setMinimumQuality] = useState(0);
  const [selectedSymbol, setSelectedSymbol] = useState<string>();
  const queryClient = useQueryClient();
  const feedPath = useMemo(() => {
    const query = new URLSearchParams({ minimum_quality: String(minimumQuality) });
    if (market !== "ALL") query.set("market", market);
    if (status !== "ALL") query.set("statuses", status);
    return `/setups?${query.toString()}`;
  }, [market, minimumQuality, status]);
  const feedQuery = useQuery({
    queryKey: ["setups", "feed", market, status, minimumQuality],
    queryFn: () => apiRequest<SetupScanFeed>(feedPath),
  });
  const summaryQuery = useQuery({
    queryKey: ["setups", "summary"],
    queryFn: () => apiRequest<SetupScanSummary>("/setups/summary"),
  });
  const opportunitiesQuery = useQuery({
    queryKey: ["setups", "opportunities"],
    queryFn: () => apiRequest<OpportunityBoard>("/setups/opportunities"),
    refetchInterval: 60_000,
  });
  const handleEvent = useCallback((event: MarketEvent) => {
    if (event.type === "setup.scan.update") {
      void queryClient.invalidateQueries({ queryKey: ["setups"] });
    }
  }, [queryClient]);
  const connection = useMarketStream(["SETUPS", "*"], handleEvent);
  const feed = feedQuery.data;
  const summary = summaryQuery.data;
  const selected = useMemo(
    () => feed?.candidates.find((item) => item.symbol === selectedSymbol) ?? feed?.candidates[0],
    [feed, selectedSymbol],
  );

  function selectCandidate(candidate: SetupCandidate) {
    setSelectedSymbol(candidate.symbol);
  }

  return (
    <div className="setup-dashboard">
      <header className="page-header setup-page-header">
        <div><span className="eyebrow">MARKET WORKSPACE / SETUP SCANNER</span><h1>Setup scanner</h1><p>Ranked Gold and NSE structure candidates with explicit confirmation, invalidation, and counter-thesis.</p></div>
        <div className="page-header__status"><StatusBadge tone="info">ENGINE V6.0.0</StatusBadge><StatusBadge tone={feed?.availability === "AVAILABLE" ? "positive" : feed?.availability === "PARTIAL" ? "warning" : "danger"}>{feed?.availability ?? "UNAVAILABLE"}</StatusBadge><StatusBadge tone={connectionTone(connection)}>{connection.toUpperCase()}</StatusBadge></div>
      </header>

      {feedQuery.isError || summaryQuery.isError ? <div className="service-error"><CircleAlert size={20} /><div><strong>Setup scanner temporarily unavailable</strong><span>No candidates or setup quality values have been substituted.</span></div></div> : null}

      <Panel className="opportunity-board">
        <div className="panel-heading panel-heading--compact"><div><span className="eyebrow">NSE EQUITY / SOURCE BASED</span><h2>Daily stock radar</h2></div><StatusBadge tone={opportunitiesQuery.data?.data_mode === "live" ? "positive" : "warning"}>{opportunitiesQuery.data?.data_mode?.toUpperCase() ?? "LOADING"}</StatusBadge></div>
        <p>Previous session high/low breaks and volatility, ordered by ATR %. A break is an observation, not an entry signal. Historical 10-session ranges are context, not price predictions.</p>
        {opportunitiesQuery.isError ? <p>Stock radar unavailable. No prices or levels have been substituted.</p> : null}
        {opportunitiesQuery.data ? <><p>{opportunitiesQuery.data.coverage} · {opportunitiesQuery.data.news_status}</p>
          {opportunitiesQuery.data.stocks.length === 0 ? <p>No configured stock has sufficient recorded quote and daily candles yet.</p> : null}
          <div className="opportunity-grid">{opportunitiesQuery.data.stocks.map((stock) => <article key={stock.symbol} className="opportunity-card">
            <div className="opportunity-card__top"><div><strong>{stock.symbol}</strong><small>{stock.name}</small></div><StatusBadge tone={stock.status === "CURRENT" ? "positive" : "warning"}>{stock.status}</StatusBadge></div>
            <strong className="opportunity-card__price">₹{Number(stock.price).toLocaleString("en-IN", { maximumFractionDigits: 2 })}</strong>
            <div className="opportunity-card__metrics"><span>Break: <b>{stock.break_state}</b></span><span>ATR 14: <b>{stock.atr14_pct ?? "—"}%</b></span><span>Prior high: <b>₹{Number(stock.previous_high).toLocaleString("en-IN")}</b></span><span>Prior low: <b>₹{Number(stock.previous_low).toLocaleString("en-IN")}</b></span></div>
            <p>{stock.ten_session_low && stock.ten_session_high ? `Historical 10-session P10–P90: ₹${Number(stock.ten_session_low).toLocaleString("en-IN")}–₹${Number(stock.ten_session_high).toLocaleString("en-IN")} (${stock.range_samples} overlapping samples)` : "10-session range unavailable: insufficient history."}</p>
            <small>{stock.source} · {formatTimestamp(stock.quote_time)} · {stock.status === "CURRENT" ? "Recent quote" : "Historical reference only"}</small>
          </article>)}</div>
          {opportunitiesQuery.data.unavailable.length > 0 ? <p>{opportunitiesQuery.data.unavailable.length} stocks excluded for missing or invalid source data.</p> : null}
        </> : null}
      </Panel>

      <Panel className="setup-summary-strip">
        <div className="setup-summary-strip__identity"><span><Radar size={18} /></span><div><strong>{market === "INDIA" ? "India setup focus" : "Cross-market setup radar"}</strong><small>STRUCTURE → CONTEXT → RISK → RANK</small></div></div>
        <div><span>SCANNED</span><strong>{summary?.scanned_instruments ?? 0}</strong><small>{summary?.gold_candidates ?? 0} Gold · {summary?.india_candidates ?? 0} India</small></div>
        <div><span>READY</span><strong className="text-positive">{summary?.ready ?? 0}</strong><small>Trigger confirmed</small></div>
        <div><span>FORMING</span><strong>{summary?.forming ?? 0}</strong><small>Threshold met</small></div>
        <div><span>WAIT</span><strong>{summary?.wait ?? 0}</strong><small>Preferred when incomplete</small></div>
        <div><span>TERMINAL</span><strong>{(summary?.invalidated ?? 0) + (summary?.expired ?? 0)}</strong><small>{summary?.invalidated ?? 0} invalidated · {summary?.expired ?? 0} expired</small></div>
        <div><span>EVIDENCE COMPLETE</span><strong>{summary?.average_completeness ?? 0}%</strong><small>No score renormalization</small></div>
        <div><span>AS OF</span><strong>{formatTimestamp(summary?.as_of)}</strong><small>Deterministic state</small></div>
      </Panel>

      <Panel className="setup-filter-panel">
        <div className="setup-filter-group"><span><SlidersHorizontal size={13} /> MARKET</span>{MARKET_FILTERS.map((item) => <button aria-pressed={market === item} key={item} onClick={() => setMarket(item)} type="button">{item}</button>)}</div>
        <div className="setup-filter-group"><span>STATUS</span>{STATUS_FILTERS.map((item) => <button aria-pressed={status === item} key={item} onClick={() => setStatus(item)} type="button">{item}</button>)}</div>
        <label className="setup-quality-filter"><span>MIN QUALITY <strong>{minimumQuality}</strong></span><input aria-label="Minimum setup quality" max="100" min="0" onChange={(event) => setMinimumQuality(Number(event.target.value))} step="5" type="range" value={minimumQuality} /></label>
      </Panel>

      <SetupCandidateDetail candidate={selected} />
      <details className="setup-candidate-browser">
        <summary>Browse {feed?.candidates.length ?? 0} ranked candidates</summary>
        <SetupScannerTable feed={feed} onSelect={selectCandidate} selected={selected} />
      </details>

      <Panel className="boundary-panel setup-boundary">
        <div className="boundary-panel__icon"><ShieldCheck size={18} /></div>
        <div><span className="eyebrow">TRUST & DECISION BOUNDARY</span><h3>Setup quality is not success probability</h3><p>The score measures configured evidence alignment only. Missing providers earn zero weighted points, high-event risk prevents READY, action labels remain disabled by default, and historical demo observations cannot be treated as live trade instructions.</p></div>
        <div className="setup-boundary__status"><Radar size={14} /><span>{feed?.scanned_instruments ?? 0} INSTRUMENTS / {feed?.profiles.length ?? 0} PROFILES</span></div>
      </Panel>
    </div>
  );
}
