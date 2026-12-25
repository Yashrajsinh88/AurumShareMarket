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
  Timeframe,
} from "@aurum/shared-types";
import { Metric, Panel, StatusBadge } from "@aurum/ui";
import { useQueries, useQuery, useQueryClient } from "@tanstack/react-query";
import { Activity, ArrowRight, Database, Radio, ServerCog, SlidersHorizontal } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useMemo, useState } from "react";

import { MarketChart, selectChartLevels, visibleChartEvents } from "@/components/market-chart";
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
import { OptionResearchStatus } from "@/features/market/option-research-status";
import { SweepPaperPanel } from "@/features/market/sweep-paper-panel";
import { previousPeriodLevels } from "@/features/market/calendar-levels";
import { nseSessionLevels } from "@/features/market/nse-session-levels";
import { useMarketStream } from "@/hooks/use-market-stream";
import { useMarketMode } from "@/hooks/use-market-mode";
import { apiRequest } from "@/lib/api";
import { formatPrice, formatTimestamp } from "@/lib/format";

const preferredSymbols = ["NIFTY", "BANKNIFTY", "RELIANCE", "XAUUSD"];
const quotePollMs = 15_000;
const timeframeLabels: Record<Timeframe, string> = {
  "5m": "5 min", "15m": "15 min", "30m": "30 min", "1h": "1 hour", "4h": "4 hours", "1D": "1 day", "1W": "1 week",
};
const cleanOverlays: OverlayState = {
  ...DEFAULT_OVERLAYS,
  structure: false,
  bosChoch: false,
  previousDay: false,
};

export function quoteStatus(
  quote: NormalizedQuote | undefined,
  mode: "demo" | "live" | undefined,
  lastUpdate: number,
  now: number,
  refreshFailed = false,
): "DEMO REPLAY" | "CURRENT" | "DELAYED" | "LAST RECORDED" | "UNAVAILABLE" {
  if (!mode || !quote || quote.data_mode !== mode || quote.quality !== "VALID" || quote.freshness === "UNAVAILABLE") {
    return "UNAVAILABLE";
  }
  if (mode === "demo") return "DEMO REPLAY";
  if (!refreshFailed && lastUpdate > 0 && now - lastUpdate < quotePollMs * 2) {
    if (quote.freshness === "LIVE") return "CURRENT";
    if (quote.freshness === "DELAYED") return "DELAYED";
  }
  return "LAST RECORDED";
}

export function displayInstrumentValue(symbol: string, value: string | undefined): string {
  if (!value || !Number.isFinite(Number(value))) return "Data unavailable";
  if (symbol === "NIFTY" || symbol === "BANKNIFTY") {
    return `${new Intl.NumberFormat("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(Number(value))} pts`;
  }
  return formatPrice(value, symbol === "XAUUSD" ? "USD" : "INR");
}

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
    typeof payload.timeframe === "string" &&
    typeof payload.timestamp === "string" &&
    typeof payload.close === "string"
  );
}

function connectionTone(state: string): "positive" | "warning" | "danger" {
  if (state === "connected") return "positive";
  if (state === "connecting" || state === "reconnecting") return "warning";
  return "danger";
}

export function CommandCenter({ niftyFocus = false }: { niftyFocus?: boolean }) {
  const queryClient = useQueryClient();
  const { mode, label: modeLabel } = useMarketMode();
  const [selectedSymbol, setActiveSymbol] = useState<string | null>(null);
  const [selectedTimeframe, setTimeframe] = useState<Timeframe>("5m");
  const activeSymbol = selectedSymbol ?? (mode === "demo" ? "XAUUSD" : "NIFTY");
  const [latestCandle, setLatestCandle] = useState<NormalizedCandle | null>(null);
  const [overlays, setOverlays] = useState<OverlayState>(cleanOverlays);
  const [showAdvanced, setShowAdvanced] = useState(niftyFocus);
  const [focusTimestamp, setFocusTimestamp] = useState<string | null>(null);
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const updateClock = () => setNow(Date.now());
    const timer = window.setInterval(updateClock, 1_000);
    document.addEventListener("visibilitychange", updateClock);
    return () => {
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", updateClock);
    };
  }, []);
  const instrumentsQuery = useQuery({
    queryKey: ["instruments"],
    queryFn: () => apiRequest<Instrument[]>("/instruments"),
  });
  const instruments = useMemo(
    () =>
      (niftyFocus ? ["NIFTY"] : preferredSymbols)
        .map((symbol) => instrumentsQuery.data?.find((item) => item.symbol === symbol))
        .filter((item): item is Instrument => Boolean(item)),
    [instrumentsQuery.data, niftyFocus],
  );
  const symbols = useMemo(() => instruments.map((item) => item.symbol), [instruments]);
  const activeInstrument = instruments.find((instrument) => instrument.symbol === activeSymbol);
  const timeframes = (Object.keys(timeframeLabels) as Timeframe[]).filter((frame) =>
    activeInstrument?.metadata_record?.supported_timeframes.includes(frame),
  );
  const timeframe = timeframes.includes(selectedTimeframe) ? selectedTimeframe : timeframes[0] ?? "5m";
  const quoteQueries = useQueries({
    queries: symbols.map((symbol) => ({
      queryKey: ["quote", symbol],
      queryFn: () => apiRequest<NormalizedQuote>(`/quotes/${symbol}`),
      staleTime: quotePollMs,
      refetchInterval: quotePollMs,
    })),
  });
  const candlesQuery = useQuery({
    queryKey: ["candles", activeSymbol, timeframe],
    queryFn: () =>
      apiRequest<NormalizedCandle[]>(`/candles/${activeSymbol}?timeframe=${timeframe}&limit=200`),
    enabled: Boolean(activeInstrument),
  });
  const structureQuery = useQuery({
    queryKey: ["structure", activeSymbol, timeframe],
    queryFn: () =>
      apiRequest<MarketStructureSnapshot>(`/structure/${activeSymbol}?timeframe=${timeframe}`),
    enabled: showAdvanced && Boolean(activeInstrument),
  });
  const calendarQueries = useQueries({ queries: (["1D", "1W"] as const).map((frame) => ({
    queryKey: ["calendar-candles", activeSymbol, frame],
    queryFn: () => apiRequest<NormalizedCandle[]>(`/candles/${activeSymbol}?timeframe=${frame}&limit=12`),
    enabled: mode === "live" && showAdvanced && Boolean(activeInstrument) &&
      (frame === "1D" ? overlays.previousDay : overlays.previousWeek),
    staleTime: 60_000,
  })) });
  const multiTimeframeQuery = useQuery({
    queryKey: ["structure", activeSymbol, "multi-timeframe"],
    queryFn: () =>
      apiRequest<MultiTimeframeState>(`/structure/${activeSymbol}/multi-timeframe`),
  });
  const structureEventsQuery = useQuery({
    queryKey: ["structure-events", activeSymbol, timeframe],
    queryFn: () =>
      apiRequest<StructureEvent[]>(`/structure/${activeSymbol}/events?timeframe=${timeframe}&limit=100`),
  });
  const liquidityEventsQuery = useQuery({
    queryKey: ["liquidity-events", activeSymbol, timeframe],
    queryFn: () =>
      apiRequest<LiquidityEvent[]>(`/liquidity/${activeSymbol}/events?timeframe=${timeframe}&limit=100`),
  });
  const breakoutEventsQuery = useQuery({
    queryKey: ["breakout-events", activeSymbol, timeframe],
    queryFn: () => apiRequest<BreakoutEvent[]>(`/breakouts/${activeSymbol}?timeframe=${timeframe}&limit=100`),
  });
  const healthQuery = useQuery({
    queryKey: ["data-health"],
    queryFn: () => apiRequest<SystemHealth>("/system/data-health"),
    refetchInterval: 15_000,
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
        isCandle(event.payload) && event.payload.timeframe === timeframe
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
    [activeSymbol, queryClient, refreshStructure, timeframe],
  );
  const connection = useMarketStream(
    symbols.length ? symbols : preferredSymbols,
    handleEvent,
  );
  const activeQuoteQuery = quoteQueries[symbols.indexOf(activeSymbol)];
  const cachedQuote = activeQuoteQuery?.data;
  const activeQuote = cachedQuote?.instrument === activeSymbol && cachedQuote.quality === "VALID" &&
    (mode !== "live" || cachedQuote.data_mode === "live")
    ? cachedQuote
    : undefined;
  const activeStatus = quoteStatus(activeQuote, mode, activeQuoteQuery?.dataUpdatedAt ?? 0, now, activeQuoteQuery?.isError);
  const isCurrent = activeStatus === "CURRENT";
  const validCandles = useMemo(() => candlesQuery.data?.filter((candle) =>
    candle.instrument === activeSymbol && candle.timeframe === timeframe && candle.quality === "VALID" &&
    candle.data_mode === mode) ?? [], [activeSymbol, candlesQuery.data, mode, timeframe]);
  const lastStoredCandle = validCandles.at(-1);
  const streamedCandle = latestCandle?.instrument === activeSymbol && latestCandle.timeframe === timeframe &&
    latestCandle.quality === "VALID" && latestCandle.data_mode === mode &&
    (!lastStoredCandle || Date.parse(latestCandle.timestamp) >= Date.parse(lastStoredCandle.timestamp))
    ? latestCandle : null;
  const chartObservation = streamedCandle ?? lastStoredCandle;
  const snapshot = structureQuery.data;
  const validStructure = chartObservation && snapshot?.available && snapshot.instrument === activeSymbol &&
    snapshot.timeframe === timeframe && snapshot.data_quality === "VALID" &&
    Date.parse(snapshot.as_of) <= Date.parse(chartObservation.timestamp)
    ? snapshot : undefined;
  const daily = calendarQueries[0]?.data;
  const weekly = calendarQueries[1]?.data;
  const calendarLevels = useMemo(() => {
    if (mode !== "live") return undefined;
    if (!chartObservation || !activeInstrument) return [];
    return [
      ...previousPeriodLevels(chartObservation, daily ?? [], "1D", activeInstrument.timezone),
      ...previousPeriodLevels(chartObservation, weekly ?? [], "1W", activeInstrument.timezone),
    ];
  }, [activeInstrument, chartObservation, daily, mode, weekly]);
  const overlayLevels = useMemo(() => {
    if (mode !== "live" || activeInstrument?.market !== "INDIA" || !chartObservation || !overlays.sessions) return calendarLevels;
    return [...(calendarLevels ?? []), ...nseSessionLevels(validCandles, chartObservation)];
  }, [activeInstrument, calendarLevels, chartObservation, mode, overlays.sessions, validCandles]);
  const chartLevels = selectChartLevels(validStructure, overlays, overlayLevels);
  const chartEvents = visibleChartEvents(validStructure, validCandles, streamedCandle);
  const eventGroups = [
    { title: "BOS / CHOCH", enabled: overlays.bosChoch, items: chartEvents.structure.map((event) => ({ ...event, name: event.event_type, price: event.broken_level })) },
    { title: "Breakouts", enabled: overlays.breakouts, items: chartEvents.breakouts.map((event) => ({ ...event, name: event.state, price: event.level })) },
    { title: "Liquidity events", enabled: overlays.liquidity, items: chartEvents.liquidity.map((event) => ({ ...event, name: event.event_type, price: event.level })) },
  ];
  const sourceHealth = healthQuery.data?.sources.find((source) =>
    source.provider === activeQuote?.source && source.capability === "market_data",
  );
  const observationAgeSeconds = activeQuote ? Math.max(0, Math.floor((now - Date.parse(activeQuote.source_timestamp)) / 1000)) : null;

  return (
    <div className="command-center command-center--simple">
      <header className="page-header">
        <div>
          <span className="eyebrow">{niftyFocus ? "NIFTY WORKSPACE" : "MARKET OVERVIEW"}</span>
          <h1>{niftyFocus ? "NIFTY 50" : "Indian market"}</h1>
          <p>{niftyFocus ? "Price and source → chart levels → paper research. Check the observation time before using any analysis." : "Choose a market, check its latest recorded price, then review the chart."}</p>
        </div>
        <div className="page-header__status">
          <StatusBadge tone="warning">{modeLabel}</StatusBadge>
          <StatusBadge tone={connectionTone(connection)}>
            APP {connection.toUpperCase()}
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

      <section aria-label="Market prices" className="quote-grid quote-grid--simple">
        {instruments.map((instrument, index) => {
          const symbol = instrument.symbol;
          const candidate = quoteQueries[index]?.data;
          const quote = candidate?.instrument === symbol && candidate.quality === "VALID" &&
            (mode !== "live" || candidate.data_mode === "live")
            ? candidate
            : undefined;
          const active = activeSymbol === symbol;
          const query = quoteQueries[index];
          const status = quoteStatus(quote, mode, query?.dataUpdatedAt ?? 0, now, query?.isError);
          const current = status === "CURRENT";
          return (
            <button
              aria-pressed={active}
              className={`quote-card quote-card--simple${active ? " quote-card--active" : ""}${!current ? " quote-card--historical" : ""}`}
              data-testid={`quote-card-${symbol}`}
              key={symbol}
              onClick={() => {
                setActiveSymbol(symbol);
                setLatestCandle(null);
                setFocusTimestamp(null);
                setOverlays(cleanOverlays);
              }}
              type="button"
            >
              <span className="quote-card__top">
                <strong>{instrument.display_name}</strong>
                <StatusBadge tone={current ? "positive" : "warning"}>
                  {status}
                </StatusBadge>
              </span>
              <span className="quote-card__price">
                {displayInstrumentValue(symbol, status === "UNAVAILABLE" ? undefined : quote?.value)}
              </span>
              <span className="quote-card__source">
                {quote ? `${quote.source} · ${formatTimestamp(quote.source_timestamp)}` : "No provider observation"}
              </span>
            </button>
          );
        })}
      </section>

      <div aria-live="polite" className={`observation-banner${isCurrent ? " observation-banner--current" : ""}`}>
        <Activity size={18} />
        <div>
          <strong>{mode === "demo" ? "Demo data — for practice only" : isCurrent ? `${activeInstrument?.display_name ?? activeSymbol}: recent provider observation` : `${activeInstrument?.display_name ?? activeSymbol}: no current price`}</strong>
          <p>{mode === "demo" ? "These values are replay data, not market prices." : isCurrent
            ? `Source ${activeQuote?.source} · ${formatTimestamp(activeQuote?.source_timestamp)}. Check the timestamp before acting.`
            : activeQuote ? `Last recorded ${formatTimestamp(activeQuote.source_timestamp)} from ${activeQuote.source}. Market may be closed or the feed may be delayed. Current analysis is paused.`
              : "The source has not supplied a valid quote. Current analysis is paused."}</p>
        </div>
        <Link href="/system/data-health">Data status <ArrowRight size={14} /></Link>
      </div>

      {niftyFocus ? <section aria-label="NIFTY feed health" className="feed-health-strip">
        <div><span>Spot quote</span><strong>{activeStatus}</strong><small>{observationAgeSeconds === null ? "No verified observation" : `${observationAgeSeconds}s since source timestamp`}</small></div>
        <div><span>Candles</span><strong>{candlesQuery.isError ? "UNAVAILABLE" : validCandles.length ? `${validCandles.length} ${timeframe} bars` : "WAITING"}</strong><small>{chartObservation ? `Last ${formatTimestamp(chartObservation.timestamp)}` : "No chart observation"}</small></div>
        <div><span>Provider pipeline</span><strong>{healthQuery.isError ? "UNAVAILABLE" : sourceHealth?.status ?? "NO RECORD"}</strong><small>{sourceHealth?.message ?? "Check data health for details"}</small></div>
        <Link href="/system/data-health">Full feed diagnostics <ArrowRight size={14} /></Link>
      </section> : null}

      <section className={`terminal-grid terminal-grid--structure${showAdvanced ? "" : " terminal-grid--simple"}`}>
        <Panel className="chart-panel">
          <div className="panel-heading">
            <div>
              <span className="eyebrow">{isCurrent ? "Candlestick chart" : "Historical candlestick chart"}</span>
              <h2>{activeInstrument?.display_name ?? activeSymbol}</h2>
            </div>
            <label className="chart-timeframe">Timeframe
              <select value={timeframe} disabled={!timeframes.length} onChange={(event) => {
                setTimeframe(event.target.value as Timeframe);
                setLatestCandle(null);
                setFocusTimestamp(null);
              }}>
                {(timeframes.length ? timeframes : [timeframe]).map((frame) =>
                  <option key={frame} value={frame}>{timeframeLabels[frame]}</option>)}
              </select>
            </label>
          </div>
          {showAdvanced ? <>
            <StructureOverlayToggles onChange={setOverlays} value={overlays} />
            <div className="chart-overlay-status">{validStructure
              ? `${mode === "demo" ? "Replay" : "Candle-based"} levels as of ${formatTimestamp(validStructure.as_of)}. Liquidity levels are inferred from price.`
              : structureQuery.isFetching ? "Loading chart structure…" : "Confirmed structure is unavailable for these candles."}</div>
            {mode === "live" && (overlays.previousDay || overlays.previousWeek) ? <div className="chart-overlay-status">
              {calendarQueries.some((query) => query.isFetching) ? "Loading previous session candles…" : "Previous day and week levels use provider daily and weekly candles."}
              {overlays.previousDay && !chartLevels.some((level) => level.source_type === "PDH") && !calendarQueries[0]?.isFetching ? " Previous day unavailable." : ""}
              {overlays.previousWeek && !chartLevels.some((level) => level.source_type === "PWH") && !calendarQueries[1]?.isFetching ? " Previous week unavailable." : ""}
            </div> : null}
            {chartLevels.length ? <ul aria-label="Visible chart levels" className="chart-level-list">
              {chartLevels.map((level) => <li key={level.id}>{level.source_type.replaceAll("_", " ")} <strong>{displayInstrumentValue(activeSymbol, level.reference_price)}</strong> {level.status && ["EQH", "EQL"].includes(level.source_type) ? `· ${level.status.replaceAll("_", " ").toLowerCase()}` : null}</li>)}
            </ul> : validStructure && (overlays.previousDay || overlays.previousWeek || overlays.liquidity || overlays.equalLevels)
              ? <div className="chart-overlay-status">No confirmed price levels for the selected overlays.</div> : null}
            {overlays.equalLevels ? <div className="chart-overlay-status"><strong>EQH / EQL</strong> · Similar confirmed swing highs or lows. {chartLevels.some((level) => ["EQH", "EQL"].includes(level.source_type)) ? "Historical levels include their last known status." : "No matching levels in this snapshot."}</div> : null}
            {overlays.sessions ? <div className="chart-overlay-status"><strong>Sessions</strong> · NSE regular-session high and low, measured from 09:15 IST through the available 5- or 15-minute candles up to 15:30 IST. {chartLevels.some((level) => level.source_type === "NSE_SESSION_HIGH") ? "Levels are for the latest chart date." : "Session levels unavailable for this instrument, timeframe, or candle coverage."}</div> : null}
            {eventGroups.filter((group) => group.enabled).map((group) => <div className="chart-overlay-status" key={group.title}>
              <strong>{group.title}</strong> {group.items.length ? <ul className="chart-event-list" aria-label={group.title}>{group.items.map((event) => <li key={event.id}>
                {event.name.replaceAll("_", " ")} · {displayInstrumentValue(activeSymbol, event.price)} · {formatTimestamp(event.confirmed_at)}
              </li>)}</ul> : <span>· No confirmed events in these candles.</span>}
            </div>)}
          </> : null}
          {validCandles.length ? (
            <MarketChart
              key={`${activeSymbol}:${timeframe}`}
              candles={validCandles}
              focusTimestamp={focusTimestamp}
              latest={streamedCandle}
              overlays={showAdvanced ? overlays : cleanOverlays}
              structure={showAdvanced ? validStructure : undefined}
              calendarLevels={showAdvanced ? overlayLevels : undefined}
            />
          ) : (
            <div className="chart-loading">
              {candlesQuery.isPending ? "Loading market candles…" : "Chart data unavailable"}
            </div>
          )}
          <div className="chart-footer">
            <span>{isCurrent ? "Recent provider data" : "Historical view · not a live signal"}</span>
            <span>Last candle: {formatTimestamp(chartObservation?.timestamp)}</span>
            <span>Source: {chartObservation?.source ?? "unavailable"}</span>
          </div>
        </Panel>

        {showAdvanced ? <aside className="intelligence-rail intelligence-rail--structure">
          {validStructure ? <MarketStatePanel
            currency={activeInstrument?.currency ?? "USD"}
            quote={isCurrent ? activeQuote : undefined}
            snapshot={validStructure}
            historical={!isCurrent}
          /> : <MarketStatePanel currency={activeInstrument?.currency ?? "USD"} quote={undefined} snapshot={undefined} />}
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
        </aside> : null}
      </section>

      <button aria-expanded={showAdvanced} className="advanced-toggle" onClick={() => setShowAdvanced((value) => !value)} type="button">
        <SlidersHorizontal size={16} /> {showAdvanced ? "Hide detailed analysis" : "Show detailed analysis"}
      </button>
      {mode === "live" && activeSymbol === "NIFTY" ? <SweepPaperPanel /> : null}
      {mode === "live" ? <OptionResearchStatus /> : null}

      {showAdvanced && isCurrent ? <section className="structure-detail-grid">
        <MultiTimeframePanel state={multiTimeframeQuery.data} />
        <EventTimeline
          breakouts={breakoutEventsQuery.data ?? []}
          liquidity={liquidityEventsQuery.data ?? []}
          onFocus={setFocusTimestamp}
          structure={structureEventsQuery.data ?? []}
        />
      </section> : null}

      {showAdvanced ? <section className="operations-grid">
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
      </section> : null}

      {showAdvanced ? <Panel className="boundary-panel phase2-boundary">
        <div className="boundary-panel__icon"><Database size={18} /></div>
        <div>
          <span className="eyebrow">EVIDENCE BOUNDARY</span>
          <h3>Deterministic structure is not a trade signal</h3>
          <p>
            BOS, CHOCH, regime, and structural liquidity are chronology-safe engine outputs.
            They do not predict direction, confirm resting orders, or provide buy/sell advice.
          </p>
        </div>
      </Panel> : null}
    </div>
  );
}
