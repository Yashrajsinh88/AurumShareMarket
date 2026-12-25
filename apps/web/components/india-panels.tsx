"use client";

import type {
  Availability,
  CorporateEventState,
  IndiaBreadthState,
  IndiaCapabilityState,
  IndiaIndexState,
  MarketStructureSnapshot,
  RelativeStrengthLabel,
  RelativeStrengthSnapshot,
  SectorRotationState,
} from "@aurum/shared-types";
import { Panel, StatusBadge } from "@aurum/ui";
import {
  ArrowDownRight,
  ArrowUpRight,
  Building2,
  ChartNoAxesCombined,
  CircleAlert,
  Landmark,
  Network,
} from "lucide-react";

import { formatPrice, formatTimestamp } from "@/lib/format";

type BadgeTone = "positive" | "warning" | "danger" | "info" | "muted";

export function indiaAvailabilityTone(value: Availability): BadgeTone {
  if (value === "AVAILABLE") return "positive";
  if (value === "PARTIAL") return "warning";
  return "danger";
}

function labelTone(value: RelativeStrengthLabel): BadgeTone {
  if (value === "STRONG") return "positive";
  if (value === "NEUTRAL") return "warning";
  if (value === "WEAK") return "danger";
  return "muted";
}

function readable(value: string | null | undefined): string {
  return value?.replaceAll("_", " ") ?? "UNAVAILABLE";
}

function signed(value: string | null | undefined, digits = 2): string {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return "UNAVAILABLE";
  const number = Number(value);
  return `${number > 0 ? "+" : ""}${number.toFixed(digits)}%`;
}

function metric(value: string | number | null | undefined, suffix = ""): string {
  if (value === null || value === undefined) return "UNAVAILABLE";
  return `${value}${suffix}`;
}

export function IndiaIndexCard({ index, structure }: { index: IndiaIndexState; structure?: MarketStructureSnapshot }) {
  const price = Number(index.price);
  const validLevels = structure?.available && index.available && Number.isFinite(price) && price > 0
    ? structure.liquidity_levels.filter((level) => ["ACTIVE", "RECLAIM_PENDING"].includes(level.status) && Number.isFinite(Number(level.reference_price)))
    : [];
  const above = validLevels.filter((level) => Number(level.reference_price) >= price).sort((a, b) => Number(a.reference_price) - Number(b.reference_price))[0];
  const below = validLevels.filter((level) => Number(level.reference_price) < price).sort((a, b) => Number(b.reference_price) - Number(a.reference_price))[0];
  const positive = Number(index.change ?? 0) >= 0;
  const Direction = positive ? ArrowUpRight : ArrowDownRight;
  return (
    <article className="india-index-card">
      <header>
        <div>
          <span>{index.symbol}</span>
          <strong>{index.display_name}</strong>
        </div>
        <StatusBadge tone={index.available ? "positive" : "danger"}>
          {index.available ? "AVAILABLE" : "UNAVAILABLE"}
        </StatusBadge>
      </header>
      <div className="india-index-card__quote">
        <strong>{formatPrice(index.price, "INR")}</strong>
        <span className={positive ? "india-change india-change--up" : "india-change india-change--down"}>
          <Direction size={14} />
          {signed(index.change_percent)}
        </span>
      </div>
      <div className="india-index-card__levels" aria-label={`${index.display_name} confirmed structural levels`}>
        <div><span>NEAREST CONFIRMED ABOVE</span><strong>{above ? formatPrice(above.reference_price, "INR") : "UNAVAILABLE"}</strong><small>{above ? `${readable(above.source_type)} · ${above.timeframe}` : "No validated level"}</small></div>
        <div><span>NEAREST CONFIRMED BELOW</span><strong>{below ? formatPrice(below.reference_price, "INR") : "UNAVAILABLE"}</strong><small>{below ? `${readable(below.source_type)} · ${below.timeframe}` : "No validated level"}</small></div>
      </div>
      <div className="india-index-card__states">
        <div><span>HIGHER TF</span><strong>{readable(index.structure?.higher_timeframe)}</strong></div>
        <div><span>INTRADAY</span><strong>{readable(index.structure?.intraday)}</strong></div>
        <div><span>REGIME</span><strong>{readable(index.regime)}</strong></div>
        <div><span>QUALITY</span><strong>{index.quality}</strong></div>
      </div>
      <footer>
        <span>{index.source ?? "NO AUTHORIZED SOURCE"}</span>
        <span>{formatTimestamp(index.as_of)}</span>
      </footer>
    </article>
  );
}

export function IndiaBreadthPanel({ breadth }: { breadth: IndiaBreadthState | undefined }) {
  const directional = (breadth?.advancers ?? 0) + (breadth?.decliners ?? 0);
  const advanceShare = directional ? ((breadth?.advancers ?? 0) / directional) * 100 : 0;
  return (
    <Panel className="india-breadth-panel">
      <div className="panel-heading panel-heading--compact">
        <div><span className="eyebrow">MARKET PARTICIPATION</span><h2>India breadth</h2></div>
        <div className="india-heading-status">
          <StatusBadge tone={breadth ? indiaAvailabilityTone(breadth.availability) : "muted"}>
            {breadth?.label.replaceAll("_", " ") ?? "UNAVAILABLE"}
          </StatusBadge>
          <Network size={18} />
        </div>
      </div>
      <div className="breadth-coverage">
        <div><span>OBSERVED UNIVERSE</span><strong>{breadth ? `${breadth.valid_constituents} / ${breadth.universe_size}` : "UNAVAILABLE"}</strong></div>
        <div><span>COVERAGE</span><strong>{metric(breadth?.coverage_percent, "%")}</strong></div>
        <div className="breadth-coverage__track" aria-label="Advancer share">
          <i style={{ width: `${advanceShare}%` }} />
        </div>
        <small>Counts reflect only validated configured constituents; no full-index scaling.</small>
      </div>
      <div className="breadth-direction-grid">
        <div><span>ADVANCERS</span><strong className="text-positive">{metric(breadth?.advancers)}</strong></div>
        <div><span>DECLINERS</span><strong className="text-negative">{metric(breadth?.decliners)}</strong></div>
        <div><span>UNCHANGED</span><strong>{metric(breadth?.unchanged)}</strong></div>
        <div><span>A / D RATIO</span><strong>{metric(breadth?.advance_decline_ratio)}</strong></div>
        <div><span>52W HIGHS</span><strong>{metric(breadth?.new_highs)}</strong></div>
        <div><span>52W LOWS</span><strong>{metric(breadth?.new_lows)}</strong></div>
      </div>
      <div className="breadth-dma-grid">
        <div><span>ABOVE 20 DMA</span><strong>{metric(breadth?.percent_above_20dma, "%")}</strong></div>
        <div><span>ABOVE 50 DMA</span><strong>{metric(breadth?.percent_above_50dma, "%")}</strong></div>
        <div><span>ABOVE 200 DMA</span><strong>{metric(breadth?.percent_above_200dma, "%")}</strong></div>
      </div>
      {breadth?.reason || breadth?.missing_metrics.length ? (
        <p className="india-panel-note">
          {breadth.reason ?? `Unavailable metrics: ${breadth.missing_metrics.join(", ")}.`}
        </p>
      ) : null}
    </Panel>
  );
}

export function SectorRotationPanel({ rotation }: { rotation: SectorRotationState | undefined }) {
  return (
    <Panel className="india-sector-panel">
      <div className="panel-heading panel-heading--compact">
        <div><span className="eyebrow">SECTOR ROTATION</span><h2>Relative leadership</h2></div>
        <div className="india-heading-status">
          <StatusBadge tone={rotation ? indiaAvailabilityTone(rotation.availability) : "muted"}>
            {rotation?.availability ?? "UNAVAILABLE"}
          </StatusBadge>
          <ChartNoAxesCombined size={18} />
        </div>
      </div>
      <div className="sector-leaders">
        <div><span>STRONGEST</span><strong>{rotation?.strongest ?? "UNAVAILABLE"}</strong></div>
        <div><span>WEAKEST</span><strong>{rotation?.weakest ?? "UNAVAILABLE"}</strong></div>
        <small>Strength score is a deterministic ranking, not a probability.</small>
      </div>
      <div className="sector-rankings">
        {rotation?.rankings.length ? rotation.rankings.map((sector) => (
          <article key={sector.index_symbol}>
            <span className="sector-rank">{String(sector.rank).padStart(2, "0")}</span>
            <div className="sector-rank__identity"><strong>{sector.sector}</strong><small>{sector.index_symbol}</small></div>
            <div className="sector-score"><i style={{ width: `${sector.score}%` }} /></div>
            <strong className="sector-score__value">{sector.score}</strong>
            <span className={Number(sector.relative_return_5d ?? 0) >= 0 ? "text-positive" : "text-negative"}>{signed(sector.relative_return_5d)}</span>
          </article>
        )) : <div className="india-empty"><CircleAlert size={15} />SECTOR RANKINGS UNAVAILABLE</div>}
      </div>
    </Panel>
  );
}

export function RelativeStrengthPanel({ snapshots }: { snapshots: RelativeStrengthSnapshot[] }) {
  return (
    <Panel className="india-relative-panel">
      <div className="panel-heading panel-heading--compact">
        <div><span className="eyebrow">STOCK UNIVERSE</span><h2>Relative-strength leaders</h2></div>
        <StatusBadge tone={snapshots.length ? "info" : "muted"}>{snapshots.length} OBSERVED</StatusBadge>
      </div>
      <div className="india-table-scroll">
        <div className="relative-table">
          <div className="relative-row relative-row--head"><span>Rank / company</span><span>Sector</span><span>Score</span><span>vs NIFTY</span><span>vs sector</span><span>5D return</span><span>5D relative</span></div>
          {snapshots.map((snapshot, index) => (
            <div className="relative-row" key={snapshot.symbol}>
              <div><small>{String(index + 1).padStart(2, "0")}</small><span><strong>{snapshot.symbol}</strong><small>{snapshot.company}</small></span></div>
              <span>{snapshot.sector}</span>
              <strong>{snapshot.score ?? "--"}</strong>
              <StatusBadge tone={labelTone(snapshot.versus_market)}>{snapshot.versus_market}</StatusBadge>
              <StatusBadge tone={labelTone(snapshot.versus_sector)}>{snapshot.versus_sector}</StatusBadge>
              <span className={Number(snapshot.stock_return_5d ?? 0) >= 0 ? "text-positive" : "text-negative"}>{signed(snapshot.stock_return_5d)}</span>
              <span className={Number(snapshot.market_relative_5d ?? 0) >= 0 ? "text-positive" : "text-negative"}>{signed(snapshot.market_relative_5d)}</span>
            </div>
          ))}
          {!snapshots.length ? <div className="india-empty"><CircleAlert size={15} />RELATIVE-STRENGTH STATE UNAVAILABLE</div> : null}
        </div>
      </div>
      <p className="india-panel-note">Phase 4 reports comparative strength only. Setup quality and trade scoring remain outside this phase.</p>
    </Panel>
  );
}

export function IndiaOfficialContextPanel({
  corporate,
  flow,
}: {
  corporate: CorporateEventState | undefined;
  flow: IndiaCapabilityState | undefined;
}) {
  return (
    <Panel className="india-official-panel">
      <div className="panel-heading panel-heading--compact">
        <div><span className="eyebrow">AUTHORIZED INDIA CONTEXT</span><h2>Filings and institutional flow</h2></div>
        <Landmark size={18} />
      </div>
      <div className="official-capabilities">
        <article>
          <header><div><Building2 size={15} /><span>CORPORATE ANNOUNCEMENTS</span></div><StatusBadge tone={corporate ? indiaAvailabilityTone(corporate.availability) : "muted"}>{corporate?.availability ?? "UNAVAILABLE"}</StatusBadge></header>
          {corporate?.events.length ? corporate.events.map((event) => (
            <div className="corporate-event" key={event.id}>
              <time>{formatTimestamp(event.published_at)}</time><strong>{event.symbol} / {event.title}</strong><small>{event.source} / {event.materiality}</small>
            </div>
          )) : <p>{corporate?.reason ?? "No authorized corporate-announcement state was received."}</p>}
        </article>
        <article>
          <header><div><Landmark size={15} /><span>FII / DII FLOW</span></div><StatusBadge tone={flow ? indiaAvailabilityTone(flow.availability) : "muted"}>{flow?.availability ?? "UNAVAILABLE"}</StatusBadge></header>
          <p>{flow?.reason ?? "No authorized institutional-flow state was received."}</p>
          <footer><span>SOURCE</span><strong>{flow?.source ?? "NOT CONFIGURED"}</strong><span>FRESHNESS</span><strong>{flow?.freshness ?? "UNAVAILABLE"}</strong></footer>
        </article>
      </div>
    </Panel>
  );
}
