import type { NormalizedQuote } from "@aurum/shared-types";
import { describe, expect, it } from "vitest";

import { displayInstrumentValue, quoteStatus } from "@/features/market/command-center";
import { formatTimestamp } from "@/lib/format";

const quote: NormalizedQuote = {
  instrument: "NIFTY",
  value: "25921.80",
  source: "upstox",
  source_timestamp: "2026-12-11T10:30:00Z",
  received_at: "2026-12-11T10:30:01Z",
  latency_ms: 100,
  freshness: "LIVE",
  quality: "VALID",
  data_mode: "live",
};

describe("market observation trust boundary", () => {
  it("only treats valid recent live quotes as current", () => {
    const received = Date.parse(quote.received_at);
    const reading = received + 1_000;
    expect(quoteStatus(quote, "live", received, reading)).toBe("CURRENT");
    expect(quoteStatus({ ...quote, freshness: "DELAYED" }, "live", received, reading)).toBe("DELAYED");
    expect(quoteStatus({ ...quote, freshness: "STALE" }, "live", received, reading)).toBe("LAST RECORDED");
    expect(quoteStatus({ ...quote, quality: "INVALID" }, "live", received, reading)).toBe("UNAVAILABLE");
    expect(quoteStatus({ ...quote, data_mode: "demo" }, "live", received, reading)).toBe("UNAVAILABLE");
    expect(quoteStatus(quote, "live", received, received + 30_000)).toBe("LAST RECORDED");
    expect(quoteStatus(quote, "live", received, reading, true)).toBe("LAST RECORDED");
  });

  it("labels index readings as points and dates in Indian market time", () => {
    expect(displayInstrumentValue("NIFTY", quote.value)).toBe("25,921.80 pts");
    expect(displayInstrumentValue("BANKNIFTY", "64552.90")).toBe("64,552.90 pts");
    expect(displayInstrumentValue("NIFTY", undefined)).toBe("Data unavailable");
    expect(formatTimestamp(quote.source_timestamp)).toContain("11 Dec 2026");
  });
});
