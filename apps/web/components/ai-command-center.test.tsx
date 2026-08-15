import type { AIChatResponse, AIHistoryItem } from "@aurum/shared-types";
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { AIAnswerPanel, AIHistoryPanel } from "./ai-panels";

const answer: AIChatResponse = {
  analysis_id: "analysis-1",
  question: "Gold abhi kaisa hai?",
  intent: "MARKET_SUMMARY",
  scope: "GOLD",
  instrument: "XAUUSD",
  as_of: "2025-03-09T10:15:00Z",
  engine_version: "8.0.0",
  generation_mode: "DETERMINISTIC",
  provider_status: "UNAVAILABLE",
  provider: null,
  model: null,
  market_state: "BULLISH",
  action: "SETUP_FORMING",
  evidence_quality: "LOW",
  summary: "Gold structure is bullish while macro evidence is unavailable.",
  sections: [{
    key: "CURRENT_STATE",
    title: "CURRENT STATE",
    claim_type: "FACT",
    summary: "Gold higher-timeframe structure is bullish.",
    bullets: ["Move: -0.0008387889565045986604540364622% DOWN"],
    citation_ids: ["gold:1"],
  }, {
    key: "MACRO_MARKET_CONTEXT",
    title: "MACRO MARKET CONTEXT",
    claim_type: "UNKNOWN",
    summary: "Gold macro direction is unavailable and was not inferred.",
    bullets: [],
    citation_ids: ["gold:1"],
  }],
  bull_case: "Acceptance above confirmed liquidity keeps a bullish scenario open.",
  bear_case: "A close below confirmed structure strengthens the bearish scenario.",
  range_case: "Two-sided structure keeps the range scenario open.",
  confirmation: ["Close above the confirmed level."],
  invalidation: ["Acceptance below support."],
  risks: ["Macro data is unavailable."],
  what_to_watch: ["Next confirmed structure event."],
  data_limitations: ["No authorized AI analysis provider is available."],
  citations: [{
    id: "gold:1",
    tool_name: "get_gold_state",
    label: "Gold normalized market state",
    source: "gold_intelligence_engine",
    source_reference: "/api/v1/gold/state",
    as_of: "2025-03-09T10:15:00Z",
    freshness: "HISTORICAL",
    quality: "VALID",
  }],
  tool_calls: [{
    name: "get_gold_state",
    arguments: { symbol: "XAUUSD" },
    succeeded: true,
    observed_at: "2025-03-09T10:15:00Z",
    error: null,
  }],
  disclaimer: "Evidence-bounded analysis is not a guarantee or trade instruction.",
};

describe("AI command-center panels", () => {
  it("labels deterministic synthesis and renders factual source references", () => {
    render(<AIAnswerPanel answer={answer} />);
    expect(screen.getAllByText("Gold abhi kaisa hai?").length).toBeGreaterThan(0);
    expect(screen.getByText("DETERMINISTIC")).toBeTruthy();
    expect(screen.getByText("FACT")).toBeTruthy();
    expect(screen.getAllByText("gold_intelligence_engine").length).toBeGreaterThan(0);
    expect(screen.getByText("/api/v1/gold/state")).toBeTruthy();
    expect(screen.getByText("Move: -0.0008388% DOWN")).toBeTruthy();
    expect(screen.getByText("No authorized AI analysis provider is available.")).toBeTruthy();
  });

  it("renders auditable user history", () => {
    const items: AIHistoryItem[] = [{
      analysis_id: "analysis-1",
      requested_at: "2025-03-09T10:15:00Z",
      completed_at: "2025-03-09T10:15:01Z",
      question: "Gold abhi kaisa hai?",
      intent: "MARKET_SUMMARY",
      instrument: "XAUUSD",
      status: "COMPLETED",
      generation_mode: "DETERMINISTIC",
      provider_status: "UNAVAILABLE",
      summary: answer.summary,
    }];
    render(<AIHistoryPanel items={items} />);
    expect(screen.getByText("Recent questions")).toBeTruthy();
    expect(screen.getAllByText("Gold abhi kaisa hai?").length).toBeGreaterThan(0);
    expect(screen.getByText("DET")).toBeTruthy();
  });
});
