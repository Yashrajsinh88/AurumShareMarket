"use client";

import type {
  EconomicEventCalendar,
  GoldAnalysis,
  GoldMacroState,
  GoldMarketState,
  GoldSessionsSnapshot,
  MarketEvent,
  MarketStructureSnapshot,
  NormalizedCandle,
} from "@aurum/shared-types";
import { Panel, StatusBadge } from "@aurum/ui";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { CircleAlert, Gauge, Gem, Radio, ShieldCheck, TrendingDown, TrendingUp } from "lucide-react";
import { useCallback, useState } from "react";

import {
  GoldAnalysisPanel,
  GoldEventsPanel,
  GoldLiquidityPanel,
  GoldMacroPanel,
  GoldSessionsPanel,
} from "@/components/gold-panels";
import { MarketChart } from "@/components/market-chart";
import {
  GOLD_OVERLAYS,
  StructureOverlayToggles,
  type OverlayState,
} from "@/components/structure-overlays";
import { useMarketStream, type ConnectionState } from "@/hooks/use-market-stream";
import { useMarketMode } from "@/hooks/use-market-mode";
import { apiRequest } from "@/lib/api";
import { formatPrice, formatTimestamp } from "@/lib/format";

function isRecord(payload: unknown): payload is Record<string, unknown> {
  return typeof payload === "object" && payload !== null;
}

function isCandle(payload: unknown): payload is NormalizedCandle {
  return isRecord(payload) && payload.instrument === "XAUUSD" && payload.timeframe === "5m" && typeof payload.close === "string";
}

function connectionTone(state: ConnectionState): "positive" | "warning" | "danger" {
  if (state === "connected") return "positive";
  if (state === "connecting" || state === "reconnecting") return "warning";
  return "danger";
}

function readable(value: string | null | undefined): string {
  return value?.replaceAll("_", " ") ?? "UNAVAILABLE";
}

function signed(value: string | null | undefined, suffix = ""): string {
  if (value === null || value === undefined) return "UNAVAILABLE";
  const number = Number(value);
  return `${number > 0 ? "+" : ""}${number.toFixed(2)}${suffix}`;
}

export function GoldDashboard() {
  const queryClient = useQueryClient();
  const { label: modeLabel } = useMarketMode();
  const [latestCandle, setLatestCandle] = useState<NormalizedCandle | null>(null);
  const [overlays, setOverlays] = useState<OverlayState>(GOLD_OVERLAYS);
  const goldQuery = useQuery({
    queryKey: ["gold", "state"],
    queryFn: () => apiRequest<GoldMarketState>("/gold/state"),
  });
  const sessionsQuery = useQuery({
    queryKey: ["gold", "sessions"],
    queryFn: () => apiRequest<GoldSessionsSnapshot>("/gold/sessions"),
  });
  const macroQuery = useQuery({
    queryKey: ["gold", "macro"],
    queryFn: () => apiRequest<GoldMacroState>("/gold/macro"),
  });
  const eventsQuery = useQuery({
    queryKey: ["gold", "events"],
    queryFn: () => apiRequest<EconomicEventCalendar>("/gold/events"),
  });
  const analysisQuery = useQuery({
    queryKey: ["gold", "analysis"],
    queryFn: () => apiRequest<GoldAnalysis>("/gold/analysis"),
  });
  const candlesQuery = useQuery({
    queryKey: ["candles", "XAUUSD", "5m"],
    queryFn: () => apiRequest<NormalizedCandle[]>("/candles/XAUUSD?timeframe=5m&limit=240"),
  });
  const structureQuery = useQuery({
    queryKey: ["structure", "XAUUSD", "5m"],
    queryFn: () => apiRequest<MarketStructureSnapshot>("/structure/XAUUSD?timeframe=5m"),
  });

  const handleEvent = useCallback((event: MarketEvent) => {
    if (event.type === "candle.update" && isCandle(event.payload)) setLatestCandle(event.payload);
    if (event.type.startsWith("gold.")) {
      void queryClient.invalidateQueries({ queryKey: ["gold"] });
    }
    if (["structure.update", "market_state.update"].includes(event.type)) {
      void queryClient.invalidateQueries({ queryKey: ["structure", "XAUUSD"] });
    }
  }, [queryClient]);
  const connection = useMarketStream(["XAUUSD"], handleEvent);
  const state = goldQuery.data;
  const changePositive = Number(state?.price_change ?? 0) >= 0;

  return (
    <div className="gold-dashboard">
      <header className="page-header gold-page-header">
        <div>
          <span className="eyebrow">MARKET WORKSPACE / GOLD INTELLIGENCE</span>
          <h1>Gold intelligence</h1>
          <p>Spot structure, global sessions, macro context, event risk, and evidence-bounded analysis.</p>
        </div>
        <div className="page-header__status">
          <StatusBadge tone="info">ENGINE V{state?.engine_version ?? "3.0.0"}</StatusBadge>
          <StatusBadge tone="warning">{modeLabel}</StatusBadge>
          <StatusBadge tone={connectionTone(connection)}>{connection.toUpperCase()}</StatusBadge>
        </div>
      </header>

      {goldQuery.isError ? (
        <div className="service-error"><CircleAlert size={20} /><div><strong>Gold intelligence temporarily unavailable</strong><span>No state has been substituted. Confirm API, database, and engine startup health.</span></div></div>
      ) : null}

      <Panel className="gold-hero">
        <div className="gold-hero__identity"><span className="gold-symbol"><Gem size={21} /></span><div><span>XAU / USD</span><strong>Spot Gold</strong><small>DEMO REPLAY · USD PER TROY OUNCE</small></div></div>
        <div className="gold-hero__price"><strong>{formatPrice(state?.quote?.value)}</strong><span className={changePositive ? "price-change price-change--up" : "price-change price-change--down"}>{changePositive ? <TrendingUp size={14} /> : <TrendingDown size={14} />}{signed(state?.price_change)} · {signed(state?.price_change_percent, "%")}</span></div>
        <div className="gold-hero__states">
          <div><span>HIGHER TF</span><strong>{readable(state?.structure?.higher_timeframe)}</strong></div>
          <div><span>INTRADAY</span><strong>{readable(state?.structure?.intraday)}</strong></div>
          <div><span>REGIME</span><strong>{readable(state?.spot_state?.regime)}</strong></div>
          <div><span>BREAKOUT</span><strong>{readable(state?.breakout.state)}</strong></div>
        </div>
        <div className="gold-hero__provenance"><StatusBadge tone={state?.available ? "positive" : "danger"}>{state?.available ? "STATE AVAILABLE" : "STATE UNAVAILABLE"}</StatusBadge><span>As of {formatTimestamp(state?.as_of)}</span><span>{state?.data_quality ?? "UNAVAILABLE"} · {state?.freshness ?? "UNAVAILABLE"}</span></div>
      </Panel>

      <section className="gold-primary-grid">
        <Panel className="chart-panel gold-chart-panel">
          <div className="panel-heading">
            <div><span className="eyebrow">5 MINUTE GOLD CANDLES</span><h2>XAUUSD · Structural workspace</h2></div>
            <div className="chart-legend"><span><i className="legend-up" /> Up</span><span><i className="legend-down" /> Down</span><span><i className="legend-session" /> Session H/L</span></div>
          </div>
          <StructureOverlayToggles onChange={setOverlays} value={overlays} />
          {candlesQuery.data ? (
            <MarketChart candles={candlesQuery.data} focusTimestamp={null} latest={latestCandle} overlays={overlays} sessions={sessionsQuery.data?.sessions} structure={structureQuery.data} />
          ) : <div className="chart-loading">{candlesQuery.isError ? "CANDLE DATA UNAVAILABLE" : "LOADING VALIDATED GOLD CANDLES…"}</div>}
          <div className="chart-footer"><span>Source: {state?.quote?.source ?? "UNAVAILABLE"}</span><span>Session times are venue-local and DST-aware</span><span>Replay: {formatTimestamp(latestCandle?.timestamp ?? state?.as_of)}</span></div>
        </Panel>
        <aside className="gold-intelligence-rail">
          <Panel className="gold-state-panel">
            <div className="panel-heading panel-heading--compact"><div><span className="eyebrow">CANONICAL GOLD STATE</span><h2>Deterministic hierarchy</h2></div><Gauge size={18} /></div>
            <div className="gold-state-list">
              <div><span>WEEKLY</span><strong>{readable(state?.structure?.structure["1W"])}</strong></div>
              <div><span>DAILY</span><strong>{readable(state?.structure?.structure["1D"])}</strong></div>
              <div><span>4 HOUR</span><strong>{readable(state?.structure?.structure["4h"])}</strong></div>
              <div><span>1 HOUR</span><strong>{readable(state?.structure?.structure["1h"])}</strong></div>
              <div><span>15 MINUTE</span><strong>{readable(state?.structure?.structure["15m"])}</strong></div>
              <div><span>5 MINUTE</span><strong>{readable(state?.structure?.structure["5m"])}</strong></div>
            </div>
            <p>{state?.structure?.summary ?? "No confirmed multi-timeframe state is available."}</p>
          </Panel>
          <GoldLiquidityPanel state={state} />
        </aside>
      </section>

      <GoldSessionsPanel snapshot={sessionsQuery.data} />

      <section className="gold-context-grid">
        <GoldMacroPanel macro={macroQuery.data} />
        <GoldEventsPanel calendar={eventsQuery.data} state={state?.event_mode} />
      </section>

      <GoldAnalysisPanel analysis={analysisQuery.data} />

      <Panel className="boundary-panel gold-boundary">
        <div className="boundary-panel__icon"><ShieldCheck size={18} /></div>
        <div><span className="eyebrow">EVIDENCE & SCOPE BOUNDARY</span><h3>Spot structural liquidity is not COMEX order-book liquidity</h3><p>Gold levels are inferred only from confirmed XAUUSD price behavior. Exchange depth, futures volume, open interest, macro releases, and event schedules remain explicitly unavailable until authorized adapters provide them. The current briefing is deterministic because no AI provider is configured.</p></div>
        <div className="gold-boundary__status"><Radio size={14} /><span>{state?.quote?.source ?? "NO MARKET SOURCE"}</span></div>
      </Panel>
    </div>
  );
}
