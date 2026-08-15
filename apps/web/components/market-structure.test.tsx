import type {
  BreakoutEvent,
  LiquidityEvent,
  MarketStructureSnapshot,
  MultiTimeframeState,
  NormalizedQuote,
  StructureEvent,
} from "@aurum/shared-types";
import { fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";

import { buildStructureMarkers, levelVisible } from "@/components/market-chart";
import {
  EventTimeline,
  MarketStatePanel,
  MultiTimeframePanel,
  buildEventTimeline,
} from "@/components/market-state";
import {
  DEFAULT_OVERLAYS,
  StructureOverlayToggles,
  type OverlayState,
} from "@/components/structure-overlays";

const timestamp = "2025-01-06T10:00:00Z";

const structureEvent: StructureEvent = {
  id: "structure-event",
  instrument: "XAUUSD",
  timeframe: "15m",
  event_type: "BULLISH_BOS",
  structure_class: "EXTERNAL",
  broken_swing_id: "swing-1",
  broken_level: "2400.00",
  break_close: "2402.00",
  penetration_atr: "0.48",
  relative_volume: null,
  acceptance: "ACCEPTED_ABOVE",
  quality: 82,
  occurred_at: timestamp,
  confirmed_at: timestamp,
  engine_version: "2.0.0",
  metadata: {},
};

const liquidityEvent: LiquidityEvent = {
  id: "liquidity-event",
  instrument: "XAUUSD",
  timeframe: "5m",
  event_type: "SELL_SIDE_SWEEP",
  level_id: "level-1",
  level_type: "PDL",
  level: "2387.60",
  extreme: "2386.90",
  status: "RECLAIMED",
  reclaimed: true,
  strength: 81,
  occurred_at: timestamp,
  confirmed_at: timestamp,
  engine_version: "2.0.0",
  metadata: {},
};

const breakoutEvent: BreakoutEvent = {
  id: "breakout-event",
  instrument: "XAUUSD",
  timeframe: "15m",
  state: "BREAKOUT_CONFIRMED",
  level_id: "level-2",
  level: "2400.00",
  close: "2402.00",
  penetration_atr: "0.48",
  acceptance: "ACCEPTED_ABOVE",
  quality: 74,
  available_components: ["close acceptance"],
  missing_components: ["flow confirmation"],
  occurred_at: timestamp,
  confirmed_at: timestamp,
  engine_version: "2.0.0",
  metadata: {},
};

const snapshot: MarketStructureSnapshot = {
  instrument: "XAUUSD",
  timeframe: "5m",
  as_of: timestamp,
  engine_version: "2.0.0",
  profile: "GOLD",
  external_structure: "BULLISH",
  internal_structure: "PULLBACK",
  regime: "TRENDING_UP",
  swings: [
    {
      id: "swing-1",
      instrument: "XAUUSD",
      timeframe: "5m",
      price: "2400.00",
      swing_type: "SWING_HIGH",
      pivot_timestamp: timestamp,
      confirmed_at: "2025-01-06T10:15:00Z",
      detected_at: "2025-01-06T10:15:01Z",
      structure_class: "EXTERNAL",
      label: "HH",
      strength: 80,
      atr: "2.5",
      engine_version: "2.0.0",
    },
  ],
  structure_events: [structureEvent],
  liquidity_levels: [
    {
      id: "level-1",
      instrument: "XAUUSD",
      timeframe: "5m",
      source_type: "PDH",
      lower_bound: "2401.90",
      upper_bound: "2402.10",
      reference_price: "2402.00",
      strength: 72,
      touch_count: 1,
      first_seen_at: timestamp,
      last_seen_at: timestamp,
      confirmed_at: timestamp,
      status: "ACTIVE",
      engine_version: "2.0.0",
      metadata: {},
    },
    {
      id: "level-2",
      instrument: "XAUUSD",
      timeframe: "5m",
      source_type: "EQL",
      lower_bound: "2387.50",
      upper_bound: "2387.70",
      reference_price: "2387.60",
      strength: 78,
      touch_count: 2,
      first_seen_at: timestamp,
      last_seen_at: timestamp,
      confirmed_at: timestamp,
      status: "ACTIVE",
      engine_version: "2.0.0",
      metadata: {},
    },
  ],
  liquidity_events: [liquidityEvent],
  breakout_events: [breakoutEvent],
  last_bos: structureEvent,
  last_choch: null,
  breakout_state: "BREAKOUT_CONFIRMED",
  freshness: "HISTORICAL",
  data_quality: "VALID",
  available: true,
  unavailable_reason: null,
};

const quote: NormalizedQuote = {
  instrument: "XAUUSD",
  value: "2395.00",
  source: "demo_replay",
  source_timestamp: timestamp,
  received_at: timestamp,
  latency_ms: 1,
  freshness: "HISTORICAL",
  quality: "VALID",
  data_mode: "demo",
};

const multi: MultiTimeframeState = {
  instrument: "XAUUSD",
  as_of: timestamp,
  engine_version: "2.0.0",
  structure: { "1W": "BULLISH", "1D": "BULLISH", "4h": "BULLISH", "1h": "PULLBACK", "15m": "BEARISH", "5m": "RECOVERY" },
  higher_timeframe: "BULLISH",
  intraday: "PULLBACK",
  lower_timeframe: "RECOVERY",
  alignment: "PARTIAL",
  summary: "Higher-timeframe structure remains bullish while intraday structure is correcting.",
  freshness: "HISTORICAL",
  data_quality: "VALID",
};

function OverlayHarness() {
  const [value, setValue] = useState<OverlayState>(DEFAULT_OVERLAYS);
  return <StructureOverlayToggles onChange={setValue} value={value} />;
}

describe("Phase 2 market structure UI", () => {
  it("renders structure labels and respects overlay visibility", () => {
    expect(buildStructureMarkers(snapshot, DEFAULT_OVERLAYS).map((marker) => marker.text)).toEqual(["HH"]);
    expect(buildStructureMarkers(snapshot, { ...DEFAULT_OVERLAYS, structure: false })).toEqual([]);
    expect(levelVisible("PDH", DEFAULT_OVERLAYS)).toBe(true);
    expect(levelVisible("EQL", DEFAULT_OVERLAYS)).toBe(false);
  });

  it("toggles structure, BOS/CHOCH, and liquidity controls", () => {
    render(<OverlayHarness />);
    const structureButton = screen.getByRole("button", { name: "STRUCTURE" });
    const bosButton = screen.getByRole("button", { name: "BOS / CHOCH" });
    const liquidityButton = screen.getByRole("button", { name: "LIQUIDITY" });
    expect(structureButton.getAttribute("aria-pressed")).toBe("true");
    expect(bosButton.getAttribute("aria-pressed")).toBe("true");
    expect(liquidityButton.getAttribute("aria-pressed")).toBe("false");
    fireEvent.click(structureButton);
    fireEvent.click(bosButton);
    fireEvent.click(liquidityButton);
    expect(structureButton.getAttribute("aria-pressed")).toBe("false");
    expect(bosButton.getAttribute("aria-pressed")).toBe("false");
    expect(liquidityButton.getAttribute("aria-pressed")).toBe("true");
  });

  it("renders market state without losing historical provenance", () => {
    render(<MarketStatePanel currency="USD" quote={quote} snapshot={snapshot} />);
    expect(screen.getAllByText("BULLISH").length).toBeGreaterThan(0);
    expect(screen.getByText("PULLBACK")).toBeTruthy();
    expect(screen.getByText("TRENDING UP")).toBeTruthy();
    expect(screen.getByText("VALID")).toBeTruthy();
    expect(screen.getByText("HISTORICAL · demo_replay")).toBeTruthy();
  });

  it("updates the multi-timeframe panel deterministically", () => {
    const rendered = render(<MultiTimeframePanel state={multi} />);
    expect(screen.getByText(multi.summary)).toBeTruthy();
    expect(screen.getByText("PARTIAL")).toBeTruthy();
    rendered.rerender(
      <MultiTimeframePanel
        state={{ ...multi, alignment: "ALIGNED", summary: "Confirmed structure is bullish across the available hierarchy." }}
      />,
    );
    expect(screen.getByText("ALIGNED")).toBeTruthy();
    expect(screen.getByText("Confirmed structure is bullish across the available hierarchy.")).toBeTruthy();
  });

  it("renders the event timeline and exposes developer details", () => {
    const focus = vi.fn();
    const timeline = buildEventTimeline([structureEvent], [liquidityEvent], [breakoutEvent]);
    expect(timeline).toHaveLength(3);
    render(
      <EventTimeline
        breakouts={[breakoutEvent]}
        liquidity={[liquidityEvent]}
        onFocus={focus}
        structure={[structureEvent]}
      />,
    );
    fireEvent.click(screen.getByText("BULLISH BOS"));
    expect(focus).toHaveBeenCalledWith(timestamp);
    fireEvent.click(screen.getByRole("button", { name: /DEBUG/ }));
    expect(screen.getByText("EVENT INSPECTOR")).toBeTruthy();
    expect(screen.getByText("0.48")).toBeTruthy();
  });
});
