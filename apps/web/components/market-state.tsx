"use client";

import type {
  BreakoutEvent,
  LiquidityEvent,
  LiquidityLevel,
  MarketStructureSnapshot,
  MultiTimeframeState,
  NormalizedQuote,
  StructureEvent,
  Timeframe,
} from "@aurum/shared-types";
import { Metric, Panel, StatusBadge } from "@aurum/ui";
import { Braces, Layers3, ListTree } from "lucide-react";
import { useMemo, useState } from "react";

import { formatPrice, formatTimestamp } from "@/lib/format";

const TIMEFRAMES: Timeframe[] = ["1W", "1D", "4h", "1h", "15m", "5m"];

function readable(value: string | undefined | null): string {
  return value?.replaceAll("_", " ") ?? "NONE";
}

function nearestLevels(levels: LiquidityLevel[], price: number) {
  const active = levels.filter((level) => ["ACTIVE", "RECLAIM_PENDING"].includes(level.status));
  const above = active
    .filter((level) => Number(level.reference_price) >= price)
    .sort((left, right) => Number(left.reference_price) - Number(right.reference_price))[0];
  const below = active
    .filter((level) => Number(level.reference_price) < price)
    .sort((left, right) => Number(right.reference_price) - Number(left.reference_price))[0];
  return { above, below };
}

export function MarketStatePanel({
  snapshot,
  quote,
  currency,
  historical = false,
}: {
  snapshot: MarketStructureSnapshot | undefined;
  quote: NormalizedQuote | undefined;
  currency: string;
  historical?: boolean;
}) {
  const nearest = useMemo(
    () => quote ? nearestLevels(snapshot?.liquidity_levels ?? [], Number(quote.value)) : null,
    [quote, snapshot?.liquidity_levels],
  );
  if (!snapshot?.available) {
    return (
      <Panel className="market-state-panel">
        <div className="panel-heading panel-heading--compact"><div><span className="eyebrow">MARKET STATE</span><h2>Structure data temporarily unavailable</h2></div><Layers3 size={18} /></div>
        <p className="structure-unavailable">A validated structure snapshot is unavailable for this chart.</p>
      </Panel>
    );
  }
  return (
    <Panel className="market-state-panel">
      <div className="panel-heading panel-heading--compact"><div><span className="eyebrow">{historical ? "HISTORICAL STRUCTURE" : "MARKET STATE"}</span><h2>{historical ? formatTimestamp(snapshot.as_of) : "Deterministic structure"}</h2></div><Layers3 size={18} /></div>
      <div className="metric-stack market-state-metrics">
        <Metric label="External structure" value={readable(snapshot.external_structure)} detail={`${snapshot.timeframe} · Engine ${snapshot.engine_version}`} />
        <Metric label="Internal structure" value={readable(snapshot.internal_structure)} />
        <Metric label="Regime" value={readable(snapshot.regime)} />
        <Metric label="Last BOS" value={snapshot.last_bos ? `${readable(snapshot.last_bos.event_type)} · ${snapshot.last_bos.timeframe}` : "NONE"} />
        <Metric label="Last CHOCH" value={snapshot.last_choch ? `${readable(snapshot.last_choch.event_type)} · ${snapshot.last_choch.timeframe}` : "NONE"} />
        {nearest ? <>
          <Metric label="Nearest liquidity ↑" value={nearest.above?.source_type ?? "NONE"} detail={nearest.above ? formatPrice(nearest.above.reference_price, currency) : undefined} />
          <Metric label="Nearest liquidity ↓" value={nearest.below?.source_type ?? "NONE"} detail={nearest.below ? formatPrice(nearest.below.reference_price, currency) : undefined} />
        </> : null}
        <Metric label="Recent event" value={readable(snapshot.liquidity_events.at(-1)?.event_type ?? snapshot.breakout_events.at(-1)?.state)} />
        <Metric label="Data quality" value={snapshot.data_quality} detail={`${snapshot.freshness} · ${quote?.source ?? "provider unavailable"}`} />
      </div>
    </Panel>
  );
}

export function MultiTimeframePanel({ state }: { state: MultiTimeframeState | undefined }) {
  return (
    <Panel className="mtf-panel">
      <div className="panel-heading panel-heading--compact"><div><span className="eyebrow">MULTI-TIMEFRAME STRUCTURE</span><h2>Structural hierarchy</h2></div><Braces size={18} /></div>
      <div className="mtf-grid">
        {TIMEFRAMES.map((timeframe) => (
          <div key={timeframe}><span>{timeframe}</span><strong>{readable(state?.structure[timeframe] ?? "INSUFFICIENT")}</strong></div>
        ))}
      </div>
      <p className="mtf-summary">{state?.summary ?? "Structure is unavailable across the hierarchy."}</p>
      <div className="mtf-footer"><StatusBadge tone="info">{state?.alignment ?? "NEUTRAL"}</StatusBadge><span>Engine {state?.engine_version ?? "—"}</span></div>
    </Panel>
  );
}

export interface TimelineItem {
  id: string;
  timestamp: string;
  timeframe: Timeframe;
  label: string;
  kind: "structure" | "liquidity" | "breakout";
  debug: Record<string, string | number | null>;
}

export function buildEventTimeline(
  structure: StructureEvent[],
  liquidity: LiquidityEvent[],
  breakouts: BreakoutEvent[],
): TimelineItem[] {
  return [
    ...structure.map((event) => ({
      id: event.id,
      timestamp: event.confirmed_at,
      timeframe: event.timeframe,
      label: readable(event.event_type),
      kind: "structure" as const,
      debug: { broken_level: event.broken_level, close: event.break_close, penetration_atr: event.penetration_atr, volume_ratio: event.relative_volume, quality: event.quality, engine: event.engine_version },
    })),
    ...liquidity.map((event) => ({
      id: event.id,
      timestamp: event.confirmed_at,
      timeframe: event.timeframe,
      label: `${readable(event.event_type)} · ${event.level_type}`,
      kind: "liquidity" as const,
      debug: { level: event.level, extreme: event.extreme, status: event.status, strength: event.strength, engine: event.engine_version },
    })),
    ...breakouts.map((event) => ({
      id: event.id,
      timestamp: event.confirmed_at,
      timeframe: event.timeframe,
      label: readable(event.state),
      kind: "breakout" as const,
      debug: { level: event.level, close: event.close, penetration_atr: event.penetration_atr, quality: event.quality, engine: event.engine_version },
    })),
  ].sort((left, right) => Date.parse(right.timestamp) - Date.parse(left.timestamp)).slice(0, 20);
}

export function EventTimeline({
  structure,
  liquidity,
  breakouts,
  onFocus,
}: {
  structure: StructureEvent[];
  liquidity: LiquidityEvent[];
  breakouts: BreakoutEvent[];
  onFocus: (timestamp: string) => void;
}) {
  const [debug, setDebug] = useState(false);
  const [selected, setSelected] = useState<TimelineItem | null>(null);
  const items = useMemo(() => buildEventTimeline(structure, liquidity, breakouts), [breakouts, liquidity, structure]);
  return (
    <Panel className="timeline-panel">
      <div className="panel-heading panel-heading--compact"><div><span className="eyebrow">RECENT MARKET EVENTS</span><h2>Structural event timeline</h2></div><button aria-pressed={debug} className="debug-toggle" onClick={() => setDebug((value) => !value)} type="button"><ListTree size={15} /> DEBUG</button></div>
      <div className="timeline-list">
        {items.length ? items.map((item) => (
          <button key={item.id} onClick={() => { setSelected(item); onFocus(item.timestamp); }} type="button">
            <time>{formatTimestamp(item.timestamp, { timeOnly: true })}</time><span><small>{item.timeframe} · {item.kind}</small><strong>{item.label}</strong></span>
          </button>
        )) : <div className="timeline-empty">No confirmed structure events yet.</div>}
      </div>
      {debug && selected ? (
        <div className="event-debug"><span className="eyebrow">EVENT INSPECTOR</span><strong>{selected.label}</strong>{Object.entries(selected.debug).map(([key, value]) => <div key={key}><span>{readable(key)}</span><code>{value ?? "UNAVAILABLE"}</code></div>)}<div><span>Confirmed</span><code>{formatTimestamp(selected.timestamp)}</code></div></div>
      ) : null}
    </Panel>
  );
}
