import { useQuery } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, type Mock, vi } from "vitest";

import { OptionResearchStatus } from "@/features/market/option-research-status";

vi.mock("@tanstack/react-query", () => ({ useQuery: vi.fn() }));

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

const closed = {
  session: "2026-12-11", status: "CLOSED", range_high: "25900", range_low: "25800",
  signal_at: "2026-12-11T06:30:00Z", side: "CE", strike: "25900", expiry: "2026-12-15",
  entry: { observed_at: "2026-12-11T06:30:00Z", price: "100" },
  exit: { observed_at: "2026-12-11T07:30:00Z", price: "110" },
  exit_reason: "TARGET", gross_pnl: "10", net_pnl: "-30", units: 1,
};

it("shows recorded paper fills and nets only closed review rows", () => {
  (useQuery as unknown as Mock).mockImplementation(({ queryKey }: { queryKey: string[] }) => {
    switch (queryKey[0]) {
      case "option-capture-status":
        return { isSuccess: true, data: { status: "RECENT", source: "upstox", observed_at: "2026-12-11T06:30:00Z", expiry: "2026-12-15", contracts_saved: 12 } };
      case "orb-paper":
        return { isSuccess: true, data: closed };
      case "orb-paper-history":
        return { isPending: false, data: [{ recorded_at: "2026-12-11T07:30:00Z", result: closed }] };
      case "orb-paper-review":
        return { data: [{ recorded_at: "2026-12-11T07:30:00Z", result: closed }, { recorded_at: "2026-12-10T08:00:00Z", result: { ...closed, session: "2026-12-10", status: "UNRESOLVED_NO_EXIT_QUOTE", net_pnl: null } }] };
      default:
        throw new Error(`Unexpected query ${queryKey[0]}`);
    }
  });
  render(<OptionResearchStatus />);
  expect(screen.getByText("Recent option snapshot received")).toBeTruthy();
  expect(screen.getAllByText(/Paper trade closed/).length).toBeGreaterThan(0);
  expect(screen.getAllByText(/₹30\.00/).length).toBeGreaterThan(0);

  fireEvent.change(screen.getByLabelText("Session"), { target: { value: "2026-12-11" } });
  fireEvent.change(screen.getByLabelText("Option units"), { target: { value: "2" } });
  fireEvent.change(screen.getByLabelText("Round-trip costs (₹)"), { target: { value: "50" } });
  fireEvent.click(screen.getByRole("button", { name: "Apply" }));
  expect((useQuery as unknown as Mock).mock.calls.some(([options]) =>
    options.queryKey[0] === "orb-paper" && options.queryKey[1].includes("units=2") &&
    options.queryKey[1].includes("round_trip_cost=50") && options.queryKey[1].includes("day=2026-12-11"),
  )).toBe(true);
});
