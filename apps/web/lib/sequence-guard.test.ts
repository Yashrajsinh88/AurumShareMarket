import { describe, expect, it } from "vitest";

import { createSequenceGuard } from "./sequence-guard";
import { reconnectDelay } from "@/hooks/use-market-stream";

describe("sequence guard", () => {
  it("rejects duplicate and out-of-order messages", () => {
    const guard = createSequenceGuard();
    expect(guard.accept(4)).toBe(true);
    expect(guard.accept(4)).toBe(false);
    expect(guard.accept(3)).toBe(false);
    expect(guard.accept(5)).toBe(true);
  });

  it("accepts a restarted sequence after reconnect reset", () => {
    const guard = createSequenceGuard();
    expect(guard.accept(20)).toBe(true);
    guard.reset();
    expect(guard.accept(1)).toBe(true);
  });
});

describe("market-stream reconnect delay", () => {
  it("uses bounded exponential backoff with deterministic jitter", () => {
    expect(reconnectDelay(1, () => 0)).toBe(800);
    expect(reconnectDelay(2, () => 0.5)).toBe(2_000);
    expect(reconnectDelay(10, () => 1)).toBe(30_000);
  });
});
