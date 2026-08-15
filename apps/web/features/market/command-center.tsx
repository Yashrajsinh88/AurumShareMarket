"use client";

import type {
  BreakoutEvent,
  Instrument,
  LiquidityEvent,
  MarketEvent,
  MarketStructureSnapshot,
  MultiTimeframeState,
  NormalizedCandle,
  NormalizedQuote,
  StructureEvent,
  SystemHealth,
} from "@aurum/shared-types";
import { Metric, Panel, StatusBadge } from "@aurum/ui";
import { useQueries, useQuery, useQueryClient } from "@tanstack/react-query";
import { Activity, ArrowRight, Database, Radio, ServerCog } from "lucide-react";
import { useCallback, useMemo, useState } from "react";

import { MarketChart } from "@/components/market-chart";
import {
  EventTimeline,
  MarketStatePanel,
  MultiTimeframePanel,
} from "@/components/market-state";
import {
  DEFAULT_OVERLAYS,
  StructureOverlayToggles,
  type OverlayState,
} from "@/components/structure-overlays";
import { useMarketStream } from "@/hooks/use-market-stream";
import { apiRequest } from "@/lib/api";
import { formatPrice, formatTimestamp } from "@/lib/format";

const preferredSymbols = ["XAUUSD", "NIFTY", "BANKNIFTY", "RELIANCE"];

function isRecord(payload: unknown): payload is Record<string, unknown> {
  return typeof payload === "object" && payload !== null;
}

function isQuote(payload: unknown): payload is NormalizedQuote {
  return (
    isRecord(payload) &&
    typeof payload.instrument === "string" &&
    typeof payload.value === "string" &&
    typeof payload.freshness === "string"
  );
}

function isCandle(payload: unknown): payload is NormalizedCandle {
  return (
    isRecord(payload) &&
    typeof payload.instrument === "string" &&
    typeof payload.timestamp === "string" &&
    typeof payload.close === "string"
  );
}

function connectionTone(state: string): "positive" | "warning" | "danger" {
  if (state === "connected") return "positive";
  if (state === "connecting" || state === "reconnecting") return "warning";
  return "danger";
}

export function CommandCenter() {
  const queryClient = useQueryClient();
  const [activeSymbol, setActiveSymbol] = useState("XAUUSD");
  const [latestCandle, setLatestCandle] = useState<NormalizedCandle | null>(null);
  const [overlays, setOverlays] = useState<OverlayState>(DEFAULT_OVERLAYS);
  const [focusTimestamp, setFocusTimestamp] = useState<string | null>(null);
  const instrumentsQuery = useQuery({
    queryKey: ["instruments"],
    queryFn: () => apiRequest<Instrument[]>("/instruments"),
  });
  const instruments = useMemo(
    () =>
      preferredSymbols
        .map((symbol) => instrumentsQuery.data?.find((item) => item.symbol === symbol))
        .filter((item): item is Instrument => Boolean(item)),
    [instrumentsQuery.data],
  );
  const symbols = useMemo(() => instruments.map((item) => item.symbol), [instruments]);
  const quoteQueries = useQueries({
    queries: symbols.map((symbol) => ({
      queryKey: ["quote", symbol],
      queryFn: () => apiRequest<NormalizedQuote>(`/quotes/${symbol}`),
      staleTime: 60_000,
    })),
  });
  const candlesQuery = useQuery({
    queryKey: ["candles", activeSymbol, "5m"],
    queryFn: () =>
      apiRequest<NormalizedCandle[]>(`/candles/${activeSymbol}?timeframe=5m&limit=200`),
  });
  const structureQuery = useQuery({
    queryKey: ["structure", activeSymbol, "5m"],
    queryFn: () =>
      apiRequest<MarketStructureSnapshot>(`/structure/${activeSymbol}?timeframe=5m`),
  });
  const multiTimeframeQuery = useQuery({
    queryKey: ["structure", activeSymbol, "multi-timeframe"],
    queryFn: () =>
      apiRequest<MultiTimeframeState>(`/structure/${activeSymbol}/multi-timeframe`),
  });
  const structureEventsQuery = useQuery({
    queryKey: ["structure-events", activeSymbol],
    queryFn: () =>
      apiRequest<StructureEvent[]>(`/structure/${activeSymbol}/events?limit=100`),
  });
  const liquidityEventsQuery = useQuery({
    queryKey: ["liquidity-events", activeSymbol],
    queryFn: () =>
      apiRequest<LiquidityEvent[]>(`/liquidity/${activeSymbol}/events?limit=100`),
  });
  const breakoutEventsQuery = useQuery({
    queryKey: ["breakout-events", activeSymbol],
    queryFn: () => apiRequest<BreakoutEvent[]>(`/breakouts/${activeSymbol}?limit=100`),
  });
  const healthQuery = useQuery({
    queryKey: ["data-health"],
    queryFn: () => apiRequest<SystemHealth>("/system/data-health"),
  });

  const refreshStructure = useCallback(
    (instrument: string) => {
      void queryClient.invalidateQueries({ queryKey: ["structure", instrument] });
      void queryClient.invalidateQueries({ queryKey: ["structure-events", instrument] });
      void queryClient.invalidateQueries({ queryKey: ["liquidity-events", instrument] });
      void queryClient.invalidateQueries({ queryKey: ["breakout-events", instrument] });
    },
    [queryClient],
  );

  const handleEvent = useCallback(
    (event: MarketEvent) => {
      if (event.type === "quote.update" && isQuote(event.payload)) {
        queryClient.setQueryData(["quote", event.instrument], event.payload);
      }
      if (
        event.type === "candle.update" &&
        event.instrument === activeSymbol &&
        isCandle(event.payload)
      ) {
        setLatestCandle(event.payload);
      }
      if (
        event.instrument === activeSymbol &&
        [
          "structure.event",
          "liquidity.event",
          "breakout.event",
          "regime.update",
          "market_state.update",
        ].includes(event.type)
      ) {
        refreshStructure(event.instrument);
      }
      if (event.type === "data_health.update") {
        void queryClient.invalidateQueries({ queryKey: ["data-health"] });
      }
    },
    [activeSymbol, queryClient, refreshStructure],
  );
  const connection = useMarketStream(
    symbols.length ? symbols : preferredSymbols,
    handleEvent,
  );
  const activeInstrument = instruments.find(
    (instrument) => instrument.symbol === activeSymbol,
  );
  const activeQuote = queryClient.getQueryData<NormalizedQuote>(["quote", activeSymbol]);
  const sourceHealth = healthQuery.data?.sources[0];

  return (
    <div className="command-center">
      <header className="page-header">
        <div>
          <span className="eyebrow">MARKET WORKSPACE / STRUCTURE</span>
          <h1>Market command center</h1>
          <p>
            Confirmed structure, inferred liquidity, and chronology-safe replay with explicit
            provenance.
          </p>
        </div>
        <div className="page-header__status">
          <StatusBadge tone="warning">DEMO DATA</StatusBadge>
          <StatusBadge tone={connectionTone(connection)}>
            {connection.toUpperCase()}
          </StatusBadge>
        </div>
      </header>

      {instrumentsQuery.isError ? (
        <div className="service-error">
          <ServerCog size={20} />
          <div>
            <strong>Market registry temporarily unavailable</strong>
            <span>No values have been substituted. Check API and database health.</span>
          </div>
        </div>
      ) : null}

      <section aria-label="Instrument replay quotes" className="quote-grid">
        {preferredSymbols.map((symbol, index) => {
          const instrument = instruments.find((item) => item.symbol === symbol);
          const quote = quoteQueries[index]?.data;
          const active = activeSymbol === symbol;
          return (
            <button
              className={active ? "quote-card quote-card--active" : "quote-card"}
              key={symbol}
              onClick={() => {
                setActiveSymbol(symbol);
                setLatestCandle(null);
                setFocusTimestamp(null);
              }}
              type="button"
            >
              <span className="quote-card__top">
                <strong>{symbol}</strong>
                <StatusBadge tone={quote ? "warning" : "muted"}>
                  {quote?.freshness ?? "UNAVAILABLE"}
                </StatusBadge>
              </span>
              <span className="quote-card__price">
                {formatPrice(
                  quote?.value,
                  instrument?.currency ?? (symbol === "XAUUSD" ? "USD" : "INR"),
                )}
              </span>
              <span className="quote-card__meta">
                {instrument?.display_name ?? "Loading registry…"}
              </span>
              <span className="quote-card__source">
                <i /> {quote?.source ?? "Awaiting provider"}
              </span>
            </button>
          );
        })}
      </section>

      <section className="terminal-grid terminal-grid--structure">
        <Panel className="chart-panel">
          <div className="panel-heading">
            <div>
              <span className="eyebrow">5 MINUTE REPLAY · STRUCTURE OVERLAY</span>
              <h2>{activeSymbol} · Candles</h2>
            </div>
            <div className="chart-legend">
              <span><i className="legend-up" /> Up</span>
              <span><i className="legend-down" /> Down</span>
            </div>
          </div>
          <StructureOverlayToggles onChange={setOverlays} value={overlays} />
          {candlesQuery.data ? (
            <MarketChart
              candles={candlesQuery.data}
              focusTimestamp={focusTimestamp}
              latest={latestCandle}
              overlays={overlays}
              structure={structureQuery.data}
            />
          ) : (
            <div className="chart-loading">
              {candlesQuery.isError ? "CANDLE DATA UNAVAILABLE" : "Loading validated candles…"}
            </div>
          )}
          <div className="chart-footer">
            <span>Source: {activeQuote?.source ?? "awaiting provider"}</span>
            <span>
              Replay timestamp: {formatTimestamp(latestCandle?.timestamp ?? activeQuote?.source_timestamp)}
            </span>
            <span>
              Received: {formatTimestamp(latestCandle?.received_at ?? activeQuote?.received_at)}
            </span>
          </div>
        </Panel>

        <aside className="intelligence-rail intelligence-rail--structure">
          <MarketStatePanel
            currency={activeInstrument?.currency ?? "USD"}
            quote={activeQuote}
            snapshot={structureQuery.data}
          />
          <Panel className="telemetry-panel telemetry-panel--compact">
            <div className="panel-heading panel-heading--compact">
              <div><span className="eyebrow">FEED TELEMETRY</span><h2>Provenance retained</h2></div>
              <Radio size={18} />
            </div>
            <div className="metric-stack">
              <Metric
                detail={activeInstrument ? `${activeInstrument.market} · ${activeInstrument.asset_class}` : undefined}
                label="Instrument"
                value={activeInstrument?.display_name ?? activeSymbol}
              />
              <Metric
                detail={activeQuote?.data_mode === "demo" ? "Historical fixture replay" : undefined}
                label="Freshness"
                value={activeQuote?.freshness ?? "UNAVAILABLE"}
              />
              <Metric
                detail={activeQuote ? `${activeQuote.latency_ms}ms transport latency` : undefined}
                label="Provider"
                value={activeQuote?.source ?? "DATA UNAVAILABLE"}
              />
            </div>
          </Panel>
        </aside>
      </section>

      <section className="structure-detail-grid">
        <MultiTimeframePanel state={multiTimeframeQuery.data} />
        <EventTimeline
          breakouts={breakoutEventsQuery.data ?? []}
          liquidity={liquidityEventsQuery.data ?? []}
          onFocus={setFocusTimestamp}
          structure={structureEventsQuery.data ?? []}
        />
      </section>

      <section className="operations-grid">
        <Panel className="operations-panel">
          <div className="panel-heading panel-heading--compact">
            <div><span className="eyebrow">PIPELINE</span><h2>Deterministic operations</h2></div>
            <Activity size={18} />
          </div>
          <div className="pipeline-row pipeline-row--phase2">
            <span className="pipeline-node pipeline-node--active">Provider replay<small>HISTORICAL</small></span>
            <ArrowRight size={15} />
            <span className="pipeline-node pipeline-node--active">Quality gate<small>VALIDATED</small></span>
            <ArrowRight size={15} />
            <span className="pipeline-node pipeline-node--active">Structure engine<small>V2.0.0</small></span>
            <ArrowRight size={15} />
            <span className="pipeline-node pipeline-node--active">Persistence<small>VERSIONED</small></span>
            <ArrowRight size={15} />
            <span className="pipeline-node pipeline-node--active">Client stream<small>{connection.toUpperCase()}</small></span>
          </div>
        </Panel>
        <Panel className="health-summary">
          <span className="eyebrow">SOURCE HEALTH</span>
          <div>
            <strong>{sourceHealth?.status ?? "UNAVAILABLE"}</strong>
            <StatusBadge tone={sourceHealth ? "warning" : "danger"}>
              {healthQuery.data?.status ?? "NO STATUS"}
            </StatusBadge>
          </div>
          <p>{sourceHealth?.message ?? "No provider health record is available."}</p>
          <span className="health-summary__time">
            Last update · {formatTimestamp(sourceHealth?.last_update_at)}
          </span>
        </Panel>
      </section>

      <Panel className="boundary-panel phase2-boundary">
        <div className="boundary-panel__icon"><Database size={18} /></div>
        <div>
          <span className="eyebrow">EVIDENCE BOUNDARY</span>
          <h3>Deterministic structure is not a trade signal</h3>
          <p>
            BOS, CHOCH, regime, and structural liquidity are chronology-safe engine outputs.
            They do not predict direction, confirm resting orders, or provide buy/sell advice.
          </p>
        </div>
      </Panel>
    </div>
  );
}
