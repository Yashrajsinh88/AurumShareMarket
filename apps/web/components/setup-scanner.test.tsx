import type { SetupCandidate, SetupScanFeed } from "@aurum/shared-types";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import {
  SetupCandidateDetail,
  SetupScannerTable,
  setupDirectionTone,
  setupStatusTone,
} from "@/components/setup-panels";

const timestamp = "2026-08-15T08:00:00Z";

afterEach(cleanup);

const candidate: SetupCandidate = {
  id: "candidate-1",
  symbol: "RELIANCE",
  display_name: "Reliance Industries",
  market: "INDIA",
  as_of: timestamp,
  detected_at: timestamp,
  expires_at: "2026-08-16T08:00:00Z",
  engine_version: "6.0.0",
  scoring_profile: "INDIA_EQUITY_V1",
  setup_type: "RELATIVE_STRENGTH_WATCH",
  direction: "BULLISH",
  status: "FORMING",
  action_label: null,
  setup_quality: 72,
  evidence_completeness: 90,
  rank: 1,
  price: "2900.00",
  components: [
    {
      key: "structure",
      label: "Structure",
      weight: 20,
      availability: "AVAILABLE",
      raw_score: 84,
      weighted_points: "16.80",
      evidence: ["Higher-timeframe structure remains bullish."],
      rationale_codes: ["CONFIRMED_MTF_STRUCTURE"],
      limitations: [],
    },
    {
      key: "news",
      label: "News risk",
      weight: 10,
      availability: "UNAVAILABLE",
      raw_score: null,
      weighted_points: "0.00",
      evidence: [],
      rationale_codes: ["NEWS_UNAVAILABLE"],
      limitations: ["No authorized news provider is configured."],
    },
  ],
  why: ["Higher-timeframe structure remains bullish."],
  confirmation: ["Confirmed acceptance above resistance at 2920."],
  invalidation: ["Acceptance below support at 2840."],
  reference_levels: [],
  risks: ["Historical demo observations cannot be treated as live."],
  counter_thesis: "Relative strength can fade before structural confirmation.",
  counter_evidence: ["News confirmation is unavailable."],
  limitations: ["The bundled universe is intentionally limited."],
  terminal_reason: null,
  freshness: "HISTORICAL",
  quality: "VALID",
  input_versions: { structure: "2.0.0", india: "4.0.0", news: "5.0.0" },
};

const feed: SetupScanFeed = {
  as_of: timestamp,
  availability: "PARTIAL",
  engine_version: "6.0.0",
  scope: "ALL",
  total: 1,
  scanned_instruments: 13,
  candidates: [candidate],
  active_filters: { minimum_quality: "0" },
  profiles: [],
  reason: "Missing evidence was not renormalized.",
};

describe("Phase 6 setup scanner UI", () => {
  it("renders rank, lifecycle, direction, setup quality, and evidence completeness", () => {
    render(<SetupScannerTable feed={feed} onSelect={vi.fn()} selected={candidate} />);
    expect(screen.getByText("#1")).toBeTruthy();
    expect(screen.getByText("RELIANCE")).toBeTruthy();
    expect(screen.getByText("FORMING")).toBeTruthy();
    expect(screen.getByText("BULLISH")).toBeTruthy();
    expect(screen.getByText("72")).toBeTruthy();
    expect(screen.getByText("90%")).toBeTruthy();
  });

  it("selects a candidate from the deterministic ranking", () => {
    const onSelect = vi.fn();
    render(<SetupScannerTable feed={feed} onSelect={onSelect} selected={undefined} />);
    fireEvent.click(screen.getByRole("button", { name: /RELIANCE/i }));
    expect(onSelect).toHaveBeenCalledWith(candidate);
  });

  it("shows confirmation, invalidation, counter-thesis, and unavailable evidence", () => {
    render(<SetupCandidateDetail candidate={candidate} />);
    expect(screen.getByText("Confirmed acceptance above resistance at 2920.")).toBeTruthy();
    expect(screen.getByText("Acceptance below support at 2840.")).toBeTruthy();
    expect(screen.getByText(candidate.counter_thesis)).toBeTruthy();
    expect(screen.getByText("No authorized news provider is configured.")).toBeTruthy();
    expect(screen.getByText("DISABLED")).toBeTruthy();
    expect(screen.queryByText(/success probability/i)).toBeNull();
  });

  it("maps lifecycle and direction states to explicit visual tones", () => {
    expect(setupStatusTone("READY")).toBe("positive");
    expect(setupStatusTone("INVALIDATED")).toBe("danger");
    expect(setupDirectionTone("BEARISH")).toBe("danger");
    expect(setupDirectionTone("NEUTRAL")).toBe("muted");
  });
});
