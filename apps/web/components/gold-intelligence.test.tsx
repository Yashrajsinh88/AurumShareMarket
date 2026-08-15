import type {
  GoldAnalysis,
  GoldMacroState,
  GoldSessionsSnapshot,
} from "@aurum/shared-types";
import { fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { describe, expect, it } from "vitest";

import {
  GoldAnalysisPanel,
  GoldMacroPanel,
  GoldSessionsPanel,
  availabilityTone,
} from "@/components/gold-panels";
import {
  GOLD_OVERLAYS,
  StructureOverlayToggles,
  type OverlayState,
} from "@/components/structure-overlays";

const timestamp = "2026-07-15T12:00:00Z";

const sessions: GoldSessionsSnapshot = {
  instrument: "XAUUSD",
  as_of: timestamp,
  engine_version: "3.0.0",
  freshness: "HISTORICAL",
  quality: "VALID",
  sessions: [
    {
      session: "LONDON",
      venue_timezone: "Europe/London",
      venue_date: "2026-07-15",
      starts_at: "2026-07-15T07:00:00Z",
      ends_at: "2026-07-15T16:00:00Z",
      status: "OPEN",
      open: "2400.00",
      high: "2410.00",
      low: "2395.00",
      close: "2407.00",
      range: "15.00",
      candle_count: 60,
      sweep_events: [],
      breakout_events: [],
      freshness: "HISTORICAL",
      quality: "VALID",
    },
  ],
};

const macro: GoldMacroState = {
  as_of: timestamp,
  availability: "UNAVAILABLE",
  state: "UNASSESSED",
  components: [
    {
      code: "DXY",
      label: "Dollar context",
      available: false,
      value: null,
      change: null,
      unit: null,
      frequency: null,
      source: null,
      observed_at: null,
      received_at: null,
      freshness: "UNAVAILABLE",
      quality: "UNAVAILABLE",
      reason: "Series is not configured by an authorized macro adapter.",
    },
  ],
  limitations: ["Series is not configured by an authorized macro adapter."],
};

const analysis: GoldAnalysis = {
  instrument: "XAUUSD",
  as_of: timestamp,
  engine_version: "3.0.0",
  generation_mode: "DETERMINISTIC",
  ai_status: "UNAVAILABLE",
  market_state: "TRENDING_UP",
  summary: "Higher-timeframe structure is bullish while intraday structure is neutral.",
  evidence_quality: "MEDIUM",
  structure: { bias: "BULLISH", explanation: "Confirmed price structure.", facts: [], unknowns: [] },
  liquidity: { bias: "BALANCED", explanation: "Two-sided levels.", facts: [], unknowns: [] },
  macro: { bias: "UNKNOWN", explanation: "Macro is unavailable.", facts: [], unknowns: ["DXY unavailable."] },
  event_risk: "UNKNOWN",
  action: "SETUP_FORMING",
  bull_case: "Acceptance above overhead structure.",
  bear_case: "Acceptance below downside structure.",
  range_case: "Rotation while neither boundary is accepted.",
  confirmation: ["Close above 2410."],
  invalidation: ["Close below 2395."],
  counter_evidence: ["Macro confirmation is unavailable."],
  risks: ["Historical replay is not live."],
  data_limitations: ["No AI provider is configured."],
};

function GoldOverlayHarness() {
  const [value, setValue] = useState<OverlayState>(GOLD_OVERLAYS);
  return <StructureOverlayToggles onChange={setValue} value={value} />;
}

describe("Phase 3 Gold intelligence UI", () => {
  it("enables and toggles DST session overlays independently", () => {
    render(<GoldOverlayHarness />);
    const button = screen.getByRole("button", { name: "SESSIONS" });
    expect(button.getAttribute("aria-pressed")).toBe("true");
    fireEvent.click(button);
    expect(button.getAttribute("aria-pressed")).toBe("false");
  });

  it("renders session ranges with venue provenance", () => {
    render(<GoldSessionsPanel snapshot={sessions} />);
    expect(screen.getByText("LONDON")).toBeTruthy();
    expect(screen.getByText("Europe/London")).toBeTruthy();
    expect(screen.getByText("$2,410.00")).toBeTruthy();
    expect(screen.getByText("60 confirmed bars")).toBeTruthy();
  });

  it("preserves explicit macro unavailability and its reason", () => {
    render(<GoldMacroPanel macro={macro} />);
    expect(availabilityTone("UNAVAILABLE")).toBe("danger");
    expect(screen.getAllByText("UNAVAILABLE").length).toBeGreaterThan(0);
    expect(screen.getByText("Series is not configured by an authorized macro adapter.")).toBeTruthy();
    expect(screen.getByText("UNASSESSED")).toBeTruthy();
  });

  it("labels deterministic output honestly and shows the counter-thesis", () => {
    render(<GoldAnalysisPanel analysis={analysis} />);
    expect(screen.getByText("AI UNAVAILABLE")).toBeTruthy();
    expect(screen.getByText("DETERMINISTIC")).toBeTruthy();
    expect(screen.getByText("COUNTER-THESIS")).toBeTruthy();
    expect(screen.getByText("Macro confirmation is unavailable.")).toBeTruthy();
    expect(screen.getByText("No AI provider is configured.")).toBeTruthy();
  });
});
