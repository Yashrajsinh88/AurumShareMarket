"use client";

import type {
  AttributionWindow,
  MarketEvent,
  WhyMovedAttribution,
  WhyMovedInstrumentCatalog,
} from "@aurum/shared-types";
import { Panel, StatusBadge } from "@aurum/ui";
import { AlertCircle, GitCompareArrows, ShieldCheck, Waypoints } from "lucide-react";
import { useCallback, useMemo, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";

import {
  AttributionLimitations,
  AttributionTimeline,
  CapabilityMatrix,
  EvidenceGroup,
  PrimaryDriverPanel,
  evidenceQualityTone,
} from "@/components/why-moved-panels";
import { useMarketStream, type ConnectionState } from "@/hooks/use-market-stream";
import { apiRequest } from "@/lib/api";
import { useMarketMode } from "@/hooks/use-market-mode";
import { formatTimestamp } from "@/lib/format";

const WINDOWS: Array<{ value: AttributionWindow; label: string }> = [
  { value: "15m", label: "15 MIN" },
  { value: "1h", label: "1 HOUR" },
  { value: "TODAY", label: "TODAY" },
  { value: "WEEK", label: "THIS WEEK" },
];

function connectionTone(state: ConnectionState): "positive" | "warning" | "danger" {
  if (state === "connected") return "positive";
  if (state === "connecting" || state === "reconnecting") return "warning";
  return "danger";
}

function moveText(value: string): string {
  const number = Number(value);
  const digits = Math.abs(number) > 0 && Math.abs(number) < 0.01 ? 4 : 2;
  return `${number > 0 ? "+" : ""}${number.toFixed(digits)}%`;
}

export function WhyMovedDashboard() {
  const { mode } = useMarketMode();
  const [selectedSymbol, setSymbol] = useState<string | null>(null);
  const symbol = selectedSymbol ?? (mode === "demo" ? "XAUUSD" : "NIFTY");
  const [window, setWindow] = useState<AttributionWindow>("1h");
  const queryClient = useQueryClient();
  const catalogQuery = useQuery({
    queryKey: ["why-moved", "catalog"],
    queryFn: () => apiRequest<WhyMovedInstrumentCatalog>("/why-moved"),
  });
  const attributionQuery = useQuery({
    queryKey: ["why-moved", symbol, window],
    queryFn: () => apiRequest<WhyMovedAttribution>(`/why-moved/${symbol}?window=${encodeURIComponent(window)}`),
  });
  const handleEvent = useCallback((event: MarketEvent) => {
    if (event.type === "candle.update" && event.instrument === symbol) {
      void queryClient.invalidateQueries({ queryKey: ["why-moved", symbol] });
    }
  }, [queryClient, symbol]);
  const connection = useMarketStream([symbol], handleEvent);
  const result = attributionQuery.data;
  const selectedInstrument = useMemo(
    () => catalogQuery.data?.instruments.find((item) => item.symbol === symbol),
    [catalogQuery.data, symbol],
  );

  return (
    <div className="why-dashboard">
      <header className="page-header why-page-header">
        <div><span className="eyebrow">MARKET WORKSPACE / EVIDENCE ATTRIBUTION</span><h1>Why market moved</h1><p>Ranked, time-bounded evidence for Gold, Indian indices, and NSE stocks—without pretending correlation proves cause.</p></div>
        <div className="page-header__status"><StatusBadge tone="info">ENGINE V7.0.0</StatusBadge><StatusBadge tone={result?.availability === "AVAILABLE" ? "positive" : "warning"}>{result?.availability ?? "LOADING"}</StatusBadge><StatusBadge tone={connectionTone(connection)}>{connection.toUpperCase()}</StatusBadge></div>
      </header>

      {catalogQuery.isError || attributionQuery.isError ? <div className="service-error"><AlertCircle size={20} /><div><strong>Attribution temporarily unavailable</strong><span>No driver, event, or confidence value has been substituted.</span></div></div> : null}

      <Panel className="why-control-panel">
        <label><span>INSTRUMENT</span><select aria-label="Attribution instrument" onChange={(event) => setSymbol(event.target.value)} value={symbol}>{catalogQuery.data?.instruments.map((item) => <option key={item.symbol} value={item.symbol}>{item.symbol} · {item.display_name}</option>)}</select></label>
        <div className="why-window-selector"><span>WINDOW</span><div>{WINDOWS.map((item) => <button aria-pressed={window === item.value} key={item.value} onClick={() => setWindow(item.value)} type="button">{item.label}</button>)}</div></div>
        <div className="why-control-context"><Waypoints size={17} /><span>{selectedInstrument?.market ?? "MARKET"}<small>{selectedInstrument?.asset_class ?? "SELECT INSTRUMENT"}</small></span></div>
      </Panel>

      <Panel className="why-summary-strip">
        <div className="why-summary-strip__identity"><span><GitCompareArrows size={19} /></span><div><strong>WHY {result?.symbol ?? symbol} MOVED</strong><small>{result?.summary ?? "Building deterministic attribution…"}</small></div></div>
        <div><span>PRICE MOVE</span><strong className={Number(result?.price_move.percent_change ?? 0) >= 0 ? "text-positive" : "text-negative"}>{result ? moveText(result.price_move.percent_change) : "--"}</strong><small>{result?.price_move.direction ?? "UNAVAILABLE"}</small></div>
        <div><span>WINDOW</span><strong>{WINDOWS.find((item) => item.value === window)?.label}</strong><small>{formatTimestamp(result?.window_start)}</small></div>
        <div><span>PRIMARY</span><strong>{result?.primary_driver?.evidence_type.replaceAll("_", " ") ?? "UNAVAILABLE"}</strong><small>{result?.primary_driver?.claim_language ?? "Insufficient driver evidence"}</small></div>
        <div><span>EVIDENCE QUALITY</span><StatusBadge tone={result ? evidenceQualityTone(result.evidence_quality) : "muted"}>{result?.evidence_quality ?? "LOADING"}</StatusBadge><small>{result?.attribution_confidence ?? 0}/100 confidence</small></div>
        <div><span>COMPLETENESS</span><strong>{result?.evidence_completeness ?? 0}%</strong><small>Available weighted evidence</small></div>
        <div><span>AS OF</span><strong>{formatTimestamp(result?.as_of)}</strong><small>{result?.price_move.freshness ?? "UNAVAILABLE"} · {result?.price_move.source ?? "NO SOURCE"}</small></div>
      </Panel>

      <div className="why-workspace-grid">
        <div className="why-driver-column">
          <PrimaryDriverPanel evidence={result?.primary_driver ?? null} />
          <EvidenceGroup empty="No supporting contributor met the evidence rules." evidence={result?.supporting_drivers ?? []} title="SUPPORTING DRIVERS" />
          <EvidenceGroup empty="No confirmed structure, liquidity, or breakout amplifier occurred in this window." evidence={result?.technical_amplifiers ?? []} title="TECHNICAL AMPLIFIERS" />
          <EvidenceGroup empty="No licensed or measured flow evidence is available for this window." evidence={result?.flow_evidence ?? []} title="FLOW / PARTICIPATION" />
          <EvidenceGroup empty="No directionally conflicting evidence was detected in the available inputs." evidence={result?.conflicting_evidence ?? []} title="CONFLICTING EVIDENCE" />
        </div>
        <AttributionTimeline timeline={result?.timeline ?? []} />
      </div>

      <CapabilityMatrix capabilities={result?.capabilities ?? []} />
      <AttributionLimitations limitations={result?.limitations ?? []} />

      <Panel className="boundary-panel why-boundary">
        <div className="boundary-panel__icon"><ShieldCheck size={18} /></div>
        <div><span className="eyebrow">ATTRIBUTION BOUNDARY</span><h3>Evidence ranking is not proof of causality</h3><p>{result?.disclaimer ?? "Only validated, time-bounded evidence is eligible. Missing feeds remain unavailable."} Technical structure can explain how a move accelerated, but it is never silently promoted into a fundamental driver.</p></div>
        <div className="why-boundary__status"><Waypoints size={14} /><span>{result?.timeline.length ?? 0} EVENTS · {result?.capabilities.length ?? 0} INPUTS</span></div>
      </Panel>
    </div>
  );
}
