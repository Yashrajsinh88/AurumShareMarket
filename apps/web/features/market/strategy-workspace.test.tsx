import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { StrategyWorkspace } from "@/features/market/strategy-workspace";

vi.mock("@/features/market/option-research-status", () => ({
  OptionResearchStatus: () => null,
}));
vi.mock("@/lib/api", () => ({
  apiRequest: async (path: string) => {
    if (path !== "/strategies") throw new Error(`Unexpected request: ${path}`);
    return ["nifty-orb", "nifty-sweep", "nifty-swing-breakout"].map((id) => ({
      id,
      name: id,
      status: "Research",
      description: "NIFTY spot research",
      data: "Upstox",
      backtest: true,
      paper: false,
      timeframes: ["5m", "15m", "30m", "1D"],
    }));
  },
}));

afterEach(cleanup);

describe("strategy timeframe selection", () => {
  it("offers every supported resolution on each runnable strategy", async () => {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(<QueryClientProvider client={client}><StrategyWorkspace /></QueryClientProvider>);
    await screen.findByRole("button", { name: /nifty-orb/i });

    for (const name of ["nifty-orb", "nifty-sweep", "nifty-swing-breakout"]) {
      fireEvent.click(screen.getByRole("button", { name: new RegExp(`^${name}`) }));
      const select = screen.getByRole("combobox", { name: "Timeframe" });
      expect(within(select).getAllByRole("option").map((option) => option.getAttribute("value")))
        .toEqual(["5m", "15m", "30m", "1D"]);
    }
    expect((screen.getByRole("combobox", { name: "Timeframe" }) as HTMLSelectElement).value)
      .toBe("1D");
  });
});
