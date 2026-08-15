"use client";

import type {
  Availability,
  EconomicEventCalendar,
  GoldAnalysis,
  GoldMacroState,
  GoldMarketState,
  GoldSessionsSnapshot,
} from "@aurum/shared-types";
import { Panel, StatusBadge } from "@aurum/ui";
import {
  BrainCircuit,
  CalendarClock,
  CircleAlert,
  Clock3,
  DatabaseZap,
  Landmark,
} from "lucide-react";

import { formatPrice, formatTimestamp } from "@/lib/format";

type BadgeTone = "positive" | "warning" | "danger" | "info" | "muted";

export function availabilityTone(value: Availability): BadgeTone {
  if (value === "AVAILABLE") return "positive";
  if (value === "PARTIAL") return "warning";
  return "danger";
}

function readable(value: string | null | undefined): string {
  return value?.replaceAll("_", " ") ?? "UNAVAILABLE";
}

export function GoldSessionsPanel({ snapshot }: { snapshot: GoldSessionsSnapshot | undefined }) {
  return (
    <Panel className="gold-sessions-panel">
      <div className="panel-heading panel-heading--compact">
        <div><span className="eyebrow">GLOBAL SESSION ENGINE</span><h2>DST-aware Gold sessions</h2></div>
        <Clock3 size={18} />
      </div>
      <div className="gold-session-grid">
        {snapshot?.sessions.map((session) => (
          <article className={`gold-session gold-session--${session.session.toLowerCase()}`} key={session.session}>
            <header>
              <div><span>{session.session.replace("NEW_YORK", "NEW YORK")}</span><small>{session.venue_timezone}</small></div>
              <StatusBadge tone={session.status === "OPEN" ? "positive" : session.status === "UPCOMING" ? "info" : "muted"}>{session.status}</StatusBadge>
            </header>
            <div className="gold-session__range">
              <div><span>HIGH</span><strong>{formatPrice(session.high)}</strong></div>
              <div><span>LOW</span><strong>{formatPrice(session.low)}</strong></div>
              <div><span>RANGE</span><strong>{session.range === null ? "UNAVAILABLE" : `$${Number(session.range).toFixed(2)}`}</strong></div>
            </div>
            <footer><span>{formatTimestamp(session.starts_at, { timeOnly: true })}–{formatTimestamp(session.ends_at, { timeOnly: true })}</span><span>{session.candle_count} confirmed bars</span></footer>
          </article>
        )) ?? <div className="gold-empty">SESSION STATE UNAVAILABLE</div>}
      </div>
    </Panel>
  );
}

export function GoldMacroPanel({ macro }: { macro: GoldMacroState | undefined }) {
  return (
    <Panel className="gold-macro-panel">
      <div className="panel-heading panel-heading--compact">
        <div><span className="eyebrow">MACRO ADAPTER LAYER</span><h2>Gold macro context</h2></div>
        <div className="gold-heading-status"><StatusBadge tone={macro ? availabilityTone(macro.availability) : "muted"}>{macro?.availability ?? "UNAVAILABLE"}</StatusBadge><DatabaseZap size={17} /></div>
      </div>
      <div className="gold-macro-summary"><span>DETERMINISTIC STATE</span><strong>{readable(macro?.state)}</strong><small>Only stored, time-bounded observations contribute.</small></div>
      <div className="gold-macro-grid">
        {macro?.components.map((component) => (
          <article className={component.available ? "gold-macro-item" : "gold-macro-item gold-macro-item--missing"} key={component.code}>
            <span>{component.code}</span>
            <strong>{component.available && component.value !== null ? `${component.value}${component.unit ? ` ${component.unit}` : ""}` : "UNAVAILABLE"}</strong>
            <small>{component.available ? `${component.source} · ${component.freshness}` : component.reason}</small>
          </article>
        )) ?? <div className="gold-empty">MACRO CONTEXT UNAVAILABLE</div>}
      </div>
    </Panel>
  );
}

export function GoldEventsPanel({ calendar, state }: { calendar: EconomicEventCalendar | undefined; state: GoldMarketState["event_mode"] | undefined }) {
  return (
    <Panel className="gold-events-panel">
      <div className="panel-heading panel-heading--compact">
        <div><span className="eyebrow">ECONOMIC EVENT MODE</span><h2>Scheduled Gold risk</h2></div>
        <CalendarClock size={18} />
      </div>
      <div className={`event-mode-banner event-mode-banner--${state?.status.toLowerCase() ?? "unavailable"}`}>
        <div><span>EVENT MODE</span><strong>{state?.status ?? "UNAVAILABLE"}</strong></div>
        <div><span>BREAKOUT RELIABILITY</span><strong>{readable(state?.breakout_reliability)}</strong></div>
        <p>{state?.reason ?? calendar?.reason ?? "No calendar state was received."}</p>
      </div>
      <div className="gold-event-list">
        {calendar?.events.length ? calendar.events.map((event) => (
          <article key={event.id}>
            <time>{formatTimestamp(event.scheduled_at)}</time>
            <div><span>{event.category}</span><strong>{event.name}</strong><small>{event.source} · {event.freshness}</small></div>
            <StatusBadge tone={event.importance === "HIGH" ? "danger" : event.importance === "MEDIUM" ? "warning" : "muted"}>{event.importance}</StatusBadge>
          </article>
        )) : <div className="gold-empty"><CircleAlert size={15} /><span>{calendar?.reason ?? "NO STORED GOLD EVENTS IN HORIZON"}</span></div>}
      </div>
    </Panel>
  );
}

export function GoldLiquidityPanel({ state }: { state: GoldMarketState | undefined }) {
  const structural = state?.structural_liquidity;
  const comex = state?.comex_exchange_liquidity;
  return (
    <Panel className="gold-liquidity-panel">
      <div className="panel-heading panel-heading--compact">
        <div><span className="eyebrow">LIQUIDITY SCOPE</span><h2>Spot structure vs exchange data</h2></div>
        <Landmark size={18} />
      </div>
      <div className="gold-liquidity-levels">
        <div><span>NEAREST ABOVE</span><strong>{structural?.nearest_above?.source_type ?? "NONE CONFIRMED"}</strong><small>{formatPrice(structural?.nearest_above?.reference_price)}</small></div>
        <div><span>NEAREST BELOW</span><strong>{structural?.nearest_below?.source_type ?? "NONE CONFIRMED"}</strong><small>{formatPrice(structural?.nearest_below?.reference_price)}</small></div>
      </div>
      <div className="comex-boundary">
        <div><span>COMEX EXCHANGE LIQUIDITY</span><StatusBadge tone={comex ? availabilityTone(comex.availability) : "muted"}>{comex?.availability ?? "UNAVAILABLE"}</StatusBadge></div>
        <p>{comex?.reason ?? "No exchange-liquidity capability state was received."}</p>
      </div>
    </Panel>
  );
}

function ListBlock({ title, items, empty }: { title: string; items: string[]; empty: string }) {
  return (
    <div className="analysis-list-block">
      <span>{title}</span>
      {items.length ? <ul>{items.map((item) => <li key={item}>{item}</li>)}</ul> : <p>{empty}</p>}
    </div>
  );
}

export function GoldAnalysisPanel({ analysis }: { analysis: GoldAnalysis | undefined }) {
  return (
    <Panel className="gold-analysis-panel">
      <div className="panel-heading panel-heading--compact">
        <div><span className="eyebrow">GOLD ANALYST</span><h2>Evidence briefing</h2></div>
        <div className="gold-heading-status"><StatusBadge tone={analysis?.ai_status === "AVAILABLE" ? "positive" : "warning"}>AI {analysis?.ai_status ?? "UNAVAILABLE"}</StatusBadge><BrainCircuit size={18} /></div>
      </div>
      {analysis ? (
        <>
          <div className="analysis-verdict">
            <div><span>MARKET STATE</span><strong>{readable(analysis.market_state)}</strong></div>
            <div><span>ACTION</span><strong>{readable(analysis.action)}</strong></div>
            <div><span>EVIDENCE</span><strong>{analysis.evidence_quality}</strong></div>
            <div><span>MODE</span><strong>{readable(analysis.generation_mode)}</strong></div>
            <p>{analysis.summary}</p>
          </div>
          <div className="analysis-cases">
            <article><span>BULL CASE</span><p>{analysis.bull_case}</p></article>
            <article><span>BEAR CASE</span><p>{analysis.bear_case}</p></article>
            <article><span>RANGE CASE</span><p>{analysis.range_case}</p></article>
          </div>
          <div className="analysis-evidence-grid">
            <ListBlock empty="No confirmation level is available." items={analysis.confirmation} title="CONFIRMATION" />
            <ListBlock empty="No invalidation level is available." items={analysis.invalidation} title="INVALIDATION" />
            <ListBlock empty="No counter-evidence was recorded." items={analysis.counter_evidence} title="COUNTER-THESIS" />
            <ListBlock empty="No additional limitation was reported." items={analysis.data_limitations} title="DATA LIMITATIONS" />
          </div>
        </>
      ) : <div className="gold-empty gold-empty--large"><BrainCircuit size={18} /><span>ANALYSIS UNAVAILABLE — NO OUTPUT WAS SUBSTITUTED</span></div>}
    </Panel>
  );
}
