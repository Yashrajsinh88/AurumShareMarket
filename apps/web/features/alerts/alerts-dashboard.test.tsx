import type { AlertEventFeed, MarketEvent } from "@aurum/shared-types";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { AlertsDashboard } from "@/features/alerts/alerts-dashboard";
import { apiRequest } from "@/lib/api";

const stream = vi.hoisted(() => ({ handler: undefined as ((event: MarketEvent) => void) | undefined }));
vi.mock("@/lib/api", () => ({ apiRequest: vi.fn() }));
vi.mock("@/hooks/use-market-stream", () => ({
  useMarketStream: (_symbols: string[], handler: (event: MarketEvent) => void) => {
    stream.handler = handler;
    return "connected";
  },
}));
const feed: AlertEventFeed = {
  as_of: "2026-08-15T08:00:00Z", total: 30, limit: 25, offset: 0, active_filters: {}, reason: null,
  alerts: [{ id: "alert-1", source_type: "SETUP", reference_id: "candidate-1", instrument: "XAUUSD",
    alert_type: "SETUP_READY", severity: "HIGH", title: "Gold ready", message: "Review evidence.",
    triggered_at: "2026-08-15T07:00:00Z", status: "ACTIVE", freshness: "HISTORICAL", quality: "VALID", payload: {} }],
};
const summary = { total: 30, active: 30, acknowledged: 0, dismissed: 0, most_recent_at: feed.as_of };
const clients: QueryClient[] = [];
function mount() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  clients.push(client);
  render(<QueryClientProvider client={client}><AlertsDashboard /></QueryClientProvider>);
}
beforeEach(() => {
  vi.mocked(apiRequest).mockReset();
  vi.mocked(apiRequest).mockImplementation(async (path) => path === "/alerts/summary" ? summary : feed);
});
afterEach(() => { cleanup(); clients.forEach((client) => client.clear()); clients.length = 0; });

describe("alert dashboard", () => {
  it("requests severity filtering and pagination from the server", async () => {
    mount();
    await screen.findByText("Gold ready");
    const severity = screen.getByText("SEVERITY").parentElement!;
    fireEvent.click(within(severity).getByRole("button", { name: "HIGH" }));
    await waitFor(() => expect(apiRequest).toHaveBeenCalledWith("/alerts?severity=HIGH&limit=25&offset=0"));
    await waitFor(() => expect((screen.getByRole("button", { name: "Next" }) as HTMLButtonElement).disabled).toBe(false));
    fireEvent.click(screen.getByRole("button", { name: "Next" }));
    await waitFor(() => expect(apiRequest).toHaveBeenCalledWith("/alerts?severity=HIGH&limit=25&offset=25"));
    fireEvent.click(screen.getByRole("button", { name: "Reset" }));
    await waitFor(() => expect(apiRequest).toHaveBeenLastCalledWith("/alerts?limit=25&offset=0"));
  });

  it("disables pending actions and displays a failed write without claiming success", async () => {
    let rejectAction: ((reason: Error) => void) | undefined;
    vi.mocked(apiRequest).mockImplementation(async (path, init) => {
      if (init?.method === "POST") return new Promise((_resolve, reject) => { rejectAction = reject; });
      return path === "/alerts/summary" ? summary : feed;
    });
    mount();
    await screen.findByText("Gold ready");
    fireEvent.click(screen.getByRole("button", { name: "Acknowledge SETUP_READY" }));
    await waitFor(() => expect((screen.getByRole("button", { name: "Dismiss SETUP_READY" }) as HTMLButtonElement).disabled).toBe(true));
    await act(async () => rejectAction?.(new Error("Session expired. Sign in again.")));
    expect(await screen.findByRole("alert")).toBeTruthy();
    expect(screen.getByText("Session expired. Sign in again.")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Acknowledge SETUP_READY" })).toBeTruthy();
  });

  it("refreshes after reconnect and displays loading without inventing counts", async () => {
    mount();
    expect(screen.getByRole("status").textContent).toBe("Loading alert events…");
    await screen.findByText("Gold ready");
    vi.mocked(apiRequest).mockClear();
    act(() => stream.handler?.({ type: "connection.ready", instrument: "SYSTEM", sequence: 0,
      emitted_at: feed.as_of, payload: {} }));
    await waitFor(() => expect(apiRequest).toHaveBeenCalledWith("/alerts?limit=25&offset=0"));
    expect(apiRequest).toHaveBeenCalledWith("/alerts/summary");
  });
});
