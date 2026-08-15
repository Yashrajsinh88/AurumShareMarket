import type { RuntimeHealth } from "@aurum/shared-types";
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { RuntimeOperationsPanel } from "./operations-panels";

const runtime: RuntimeHealth = {
  status: "DEGRADED",
  version: "9.0.0",
  data_mode: "demo",
  uptime_seconds: 3720,
  rate_limit_backend: "local",
  websocket_connections: 2,
  market_stream_running: true,
  stream_reconnect_count: 1,
  active_provider: "demo_replay",
  provider_failover_count: 0,
  components: [
    { name: "database", status: "OPERATIONAL", required: true, latency_ms: 3.2, detail: null },
    { name: "redis", status: "DEGRADED", required: false, latency_ms: null, detail: "Local limits apply." },
  ],
};

describe("Phase 9 runtime operations panel", () => {
  it("shows degraded dependencies without hiding the active fallback", () => {
    render(<RuntimeOperationsPanel runtime={runtime} />);
    expect(screen.getAllByText("DEGRADED").length).toBeGreaterThan(0);
    expect(screen.getByText("LOCAL")).toBeTruthy();
    expect(screen.getByText("demo_replay")).toBeTruthy();
    expect(screen.getByText("Local limits apply.")).toBeTruthy();
  });
});
