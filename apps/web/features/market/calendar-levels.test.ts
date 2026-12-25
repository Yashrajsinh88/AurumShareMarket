import type { NormalizedCandle } from "@aurum/shared-types";
import { expect, it } from "vitest";

import { previousPeriodLevels } from "@/features/market/calendar-levels";

const base: NormalizedCandle = {
  instrument: "NIFTY", timeframe: "5m", timestamp: "2026-12-11T09:00:00Z",
  open: "100", high: "125", low: "90", close: "110", volume: null,
  source: "upstox", received_at: "2026-12-12T05:00:00Z", latency_ms: 0,
  freshness: "HISTORICAL", quality: "VALID", data_mode: "live",
};

it("uses the previous provider week and ignores current-week and demo highs", () => {
  const previous = { ...base, timeframe: "1W" as const, timestamp: "2026-11-29T18:30:00Z" };
  const current = { ...previous, timestamp: "2026-12-06T18:30:00Z", high: "180" };
  const replay = { ...previous, data_mode: "demo" as const, high: "500" };
  expect(previousPeriodLevels(base, [current, replay, previous], "1W", "Asia/Kolkata")).toMatchObject([
    { source_type: "PWH", reference_price: "125" },
    { source_type: "PWL", reference_price: "90" },
  ]);
});
