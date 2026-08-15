import type {
  CorporateEventState,
  IndiaBreadthState,
  IndiaCapabilityState,
  RelativeStrengthSnapshot,
  SectorRotationState,
} from "@aurum/shared-types";
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import {
  IndiaBreadthPanel,
  IndiaOfficialContextPanel,
  RelativeStrengthPanel,
  SectorRotationPanel,
  indiaAvailabilityTone,
} from "@/components/india-panels";

const timestamp = "2025-01-06T09:15:00Z";

const breadth: IndiaBreadthState = {
  as_of: timestamp,
  engine_version: "4.0.0",
  availability: "PARTIAL",
  label: "POSITIVE",
  universe_size: 12,
  valid_constituents: 10,
  coverage_percent: "83.33",
  advancers: 6,
  decliners: 3,
  unchanged: 1,
  advance_decline_ratio: "2.00",
  new_highs: null,
  new_lows: null,
  percent_above_20dma: "70.00",
  percent_above_50dma: "60.00",
  percent_above_200dma: null,
  up_volume: "5200.00",
  down_volume: "2400.00",
  volume_scope: "LATEST_VALIDATED_BAR",
  missing_metrics: ["new_highs", "new_lows", "percent_above_200dma"],
  freshness: "HISTORICAL",
  quality: "VALID",
  reason: "Coverage is partial because two constituents are unavailable.",
};

const sectors: SectorRotationState = {
  as_of: timestamp,
  engine_version: "4.0.0",
  availability: "AVAILABLE",
  expected_sectors: 2,
  ranked_sectors: 2,
  strongest: "IT",
  weakest: "BANKS",
  reason: null,
  rankings: [
    {
      sector: "IT",
      index_symbol: "NIFTYIT",
      score: 78,
      rank: 1,
      return_1d: "1.20",
      return_5d: "3.50",
      return_20d: "7.10",
      relative_return_5d: "1.80",
      breadth_percent: "75.00",
      volume_ratio: "1.10",
      component_scores: { relative_return: 80 },
      missing_components: [],
      freshness: "HISTORICAL",
      quality: "VALID",
    },
    {
      sector: "BANKS",
      index_symbol: "BANKNIFTY",
      score: 43,
      rank: 2,
      return_1d: "-0.20",
      return_5d: "0.40",
      return_20d: "2.10",
      relative_return_5d: "-1.30",
      breadth_percent: "33.33",
      volume_ratio: null,
      component_scores: { relative_return: 35 },
      missing_components: ["volume_confirmation"],
      freshness: "HISTORICAL",
      quality: "VALID",
    },
  ],
};

const relativeStrength: RelativeStrengthSnapshot[] = [
  {
    symbol: "TCS",
    company: "Tata Consultancy Services",
    sector: "IT",
    as_of: timestamp,
    engine_version: "4.0.0",
    availability: "AVAILABLE",
    score: 82,
    versus_market: "STRONG",
    versus_sector: "NEUTRAL",
    stock_return_1d: "1.10",
    stock_return_5d: "4.20",
    stock_return_20d: "8.00",
    market_relative_5d: "2.30",
    sector_relative_5d: "0.70",
    benchmark_symbol: "NIFTY",
    sector_benchmark_symbol: "NIFTYIT",
    missing_components: [],
    freshness: "HISTORICAL",
    quality: "VALID",
    reason: null,
  },
];

const corporate: CorporateEventState = {
  as_of: timestamp,
  availability: "UNAVAILABLE",
  events: [],
  source: null,
  reason: "No authorized corporate-announcement provider is configured.",
};

const flow: IndiaCapabilityState = {
  capability: "FII_DII_FLOW",
  availability: "UNAVAILABLE",
  as_of: timestamp,
  source: null,
  freshness: "UNAVAILABLE",
  quality: "UNAVAILABLE",
  reason: "No authorized FII/DII source is configured.",
};

describe("Phase 4 India intelligence UI", () => {
  it("shows observed breadth coverage without implying full-index coverage", () => {
    render(<IndiaBreadthPanel breadth={breadth} />);
    expect(indiaAvailabilityTone("PARTIAL")).toBe("warning");
    expect(screen.getByText("10 / 12")).toBeTruthy();
    expect(screen.getByText("83.33%")).toBeTruthy();
    expect(screen.getByText("Counts reflect only validated configured constituents; no full-index scaling.")).toBeTruthy();
    expect(screen.getByText("Coverage is partial because two constituents are unavailable.")).toBeTruthy();
  });

  it("renders ordered sector leadership and states that scores are not probabilities", () => {
    render(<SectorRotationPanel rotation={sectors} />);
    expect(screen.getByText("STRONGEST")).toBeTruthy();
    expect(screen.getAllByText("IT").length).toBeGreaterThan(0);
    expect(screen.getAllByText("BANKS").length).toBeGreaterThan(0);
    expect(screen.getByText("Strength score is a deterministic ranking, not a probability.")).toBeTruthy();
  });

  it("separates market and sector relative strength from setup scoring", () => {
    render(<RelativeStrengthPanel snapshots={relativeStrength} />);
    expect(screen.getByText("TCS")).toBeTruthy();
    expect(screen.getByText("STRONG")).toBeTruthy();
    expect(screen.getByText("NEUTRAL")).toBeTruthy();
    expect(screen.getByText("Phase 4 reports comparative strength only. Setup quality and trade scoring remain outside this phase.")).toBeTruthy();
  });

  it("preserves explicit unavailability for official filings and FII/DII flow", () => {
    render(<IndiaOfficialContextPanel corporate={corporate} flow={flow} />);
    expect(screen.getAllByText("UNAVAILABLE").length).toBeGreaterThanOrEqual(2);
    expect(screen.getByText("No authorized corporate-announcement provider is configured.")).toBeTruthy();
    expect(screen.getByText("No authorized FII/DII source is configured.")).toBeTruthy();
    expect(screen.getByText("NOT CONFIGURED")).toBeTruthy();
  });
});
