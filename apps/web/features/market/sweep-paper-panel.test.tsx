import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";

import { SweepPaperPanel } from "@/features/market/sweep-paper-panel";
import { apiRequest } from "@/lib/api";

const journal = [
  {
    sequence: 3,
    recorded_at: "2026-12-21T10:00:00Z",
    result: {
      snapshot: { session: "2026-12-21", status: "SIGNAL", reason: "Confirmed", signal: { side: "CE", confirmed_at: "2026-12-21T09:00:00Z", reference_close: "25000", spot_stop: "24990", spot_target: "25015" }, last_completed_at: "2026-12-21T10:00:00Z" },
      status: "CLOSED", reason: "SPOT_TARGET", strike: "25000", units: 65, expiry: "2026-12-22",
      entry: { price: "101", observed_at: "2026-12-21T09:01:00Z" },
      exit: { price: "110", observed_at: "2026-12-21T09:30:00Z" },
      gross_pnl: "585", after_brokerage_pnl: "545", net_pnl: null,
      cost_note: "Taxes and additional slippage not modelled.", mark: null,
    },
  },
  {
    sequence: 2, recorded_at: "2026-12-21T09:01:00Z",
    result: { snapshot: { session: "2026-12-21" }, status: "OPEN", reason: "ASK_FILL" },
  },
  {
    sequence: 1, recorded_at: "2026-12-20T09:00:00Z",
    result: {
      snapshot: { session: "2026-12-20", signal: null }, status: "SKIPPED",
      reason: "NO_USABLE_ENTRY_ASK", strike: null, entry: null, exit: null,
      cost_note: "Taxes and additional slippage not modelled.",
    },
  },
];

vi.mock("@/lib/api", () => ({
  apiRequest: vi.fn(async (path: string) => path.includes("/sweep-paper/history") ? journal : journal[0].result.snapshot),
}));

afterEach(cleanup);

it("shows latest result per session, fills, after-brokerage P&L and skip reason", async () => {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><SweepPaperPanel /></QueryClientProvider>);
  expect(await screen.findByText(/After brokerage ₹545\.00/)).toBeTruthy();
  expect(screen.getAllByText(/No usable option ask within the entry window/i).length).toBeGreaterThan(0);
  expect(screen.getByText(/₹101\.00/)).toBeTruthy();
  expect(screen.getByText(/₹110\.00/)).toBeTruthy();
  expect(screen.getByText(/Journal updates \(2\)/)).toBeTruthy();
});


it("uses a danger badge for a closed paper loss", async () => {
  const loss = structuredClone(journal);
  loss[0].result.after_brokerage_pnl = "-45";
  vi.mocked(apiRequest).mockImplementation(async (path: string) =>
    path.includes("/sweep-paper/history") ? loss : loss[0].result.snapshot,
  );
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><SweepPaperPanel /></QueryClientProvider>);
  await screen.findByText(/After brokerage/);
  expect(document.querySelector(".sweep-session .status-badge--danger")).toBeTruthy();
});
