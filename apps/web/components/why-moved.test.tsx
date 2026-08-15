import type {
  AttributionCapability,
  AttributionTimelineEvent,
  RankedAttributionEvidence,
} from "@aurum/shared-types";
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import {
  AttributionTimeline,
  CapabilityMatrix,
  EvidenceGroup,
  PrimaryDriverPanel,
  evidenceQualityTone,
} from "./why-moved-panels";

const timestamp = "2026-08-15T10:00:00Z";

const evidence: RankedAttributionEvidence = {
  id: "news:1",
  rank: 1,
  category: "PRIMARY_DRIVER",
  claim_language: "Most consistent with",
  evidence_type: "NEWS",
  title: "Policy event aligned with the move",
  detail: "Temporal alignment is evidence, not proof of causality.",
  direction: "SUPPORTS_MOVE",
  score: 82,
  observed_at: timestamp,
  source: "official-source",
  source_reference: "event-1",
  quality: "VALID",
  values: {},
  rationale_codes: ["TIME_BOUNDED_NEWS"],
  limitations: [],
};

const timeline: AttributionTimelineEvent[] = [{
  id: "timeline:1",
  occurred_at: timestamp,
  event_type: "NEWS",
  title: "Policy event aligned with the move",
  detail: "Received before the observed move completed.",
  source: "official-source",
  evidence_id: evidence.id,
  importance: 82,
  quality: "VALID",
}];

const capabilities: AttributionCapability[] = [{
  capability: "AUTHORIZED_NEWS",
  availability: "UNAVAILABLE",
  weight: 15,
  source: null,
  freshness: "UNAVAILABLE",
  quality: "UNAVAILABLE",
  reason: "No authorized news adapter is configured.",
}];

describe("why-market-moved panels", () => {
  it("renders ranked evidence and its non-causal wording", () => {
    render(<PrimaryDriverPanel evidence={evidence} />);
    expect(screen.getByText("Most consistent with")).toBeTruthy();
    expect(screen.getByText("Policy event aligned with the move")).toBeTruthy();
    expect(screen.getByText(/not proof of causality/i)).toBeTruthy();
  });

  it("keeps a missing primary driver visibly unavailable", () => {
    render(<PrimaryDriverPanel evidence={null} />);
    expect(screen.getByText("No evidence-backed primary driver")).toBeTruthy();
    expect(screen.getByText("UNAVAILABLE")).toBeTruthy();
  });

  it("renders timeline, unavailable capability, and empty evidence states", () => {
    render(<><AttributionTimeline timeline={timeline} /><CapabilityMatrix capabilities={capabilities} /><EvidenceGroup empty="No flow evidence." evidence={[]} title="FLOW" /></>);
    expect(screen.getByText("EVENT TIMELINE")).toBeTruthy();
    expect(screen.getByText("No authorized news adapter is configured.")).toBeTruthy();
    expect(screen.getByText("No flow evidence.")).toBeTruthy();
  });

  it("maps insufficient evidence quality to danger", () => {
    expect(evidenceQualityTone("INSUFFICIENT")).toBe("danger");
  });
});
