import { expect, test } from "@playwright/test";

test("India live workspace uses Upstox and keeps Gold unavailable", async ({ page }) => {
  test.skip(process.env.E2E_LIVE !== "1", "Requires an authorized India-only live stack");
  const pageErrors: string[] = [];
  page.on("pageerror", (error) => pageErrors.push(error.message));
  await page.goto("/");
  await page.getByRole("tab", { name: "Register" }).click();
  await page.getByLabel("Email address").fill(`india-live-${Date.now()}@example.com`);
  await page.locator('input[name="password"]').fill(`LocalLive-${Date.now()}-Check!`);
  await page.getByRole("button", { name: "Create secure account" }).click();
  await expect(page.getByRole("heading", { name: "Indian market" })).toBeVisible();
  await expect(page.getByText("LIVE SOURCE", { exact: true }).first()).toBeVisible();
  const quote = await page.request.get("/api/v1/quotes/NIFTY");
  expect(quote.status()).toBe(200);
  const payload = await quote.json();
  expect(payload.source).toBe("upstox");
  expect(payload.data_mode).toBe("live");
  expect(Number(payload.value)).toBeGreaterThan(0);
  expect(["LIVE", "DELAYED", "STALE"]).toContain(payload.freshness);
  const expectedNifty = `${new Intl.NumberFormat("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(Number(payload.value))} pts`;
  await expect(page.getByTestId("quote-card-NIFTY")).toContainText(expectedNifty);
  await expect(page.getByTestId("quote-card-NIFTY")).toContainText("upstox");
  await expect(page.getByTestId("quote-card-XAUUSD")).toHaveCount(0);
  const bankPayload = await (await page.request.get("/api/v1/quotes/BANKNIFTY")).json();
  const expectedBank = `${new Intl.NumberFormat("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(Number(bankPayload.value))} pts`;
  await expect(page.getByTestId("quote-card-BANKNIFTY")).toContainText(expectedBank);
  const catalog = await (await page.request.get("/api/v1/markets")).json();
  expect(catalog.available_symbols).toContain("NIFTY");
  expect(catalog.available_symbols).not.toContain("XAUUSD");
  const candles = await (await page.request.get("/api/v1/candles/NIFTY?limit=10")).json();
  expect(candles.length).toBeGreaterThan(0);
  expect(candles.every((c: { source: string; data_mode: string }) =>
    c.source === "upstox" && c.data_mode === "live")).toBe(true);
  await page.getByRole("button", { name: "Show detailed analysis" }).click();
  await page.getByRole("button", { name: "PDH / PDL", exact: true }).click();
  await page.getByRole("button", { name: "PWH / PWL", exact: true }).click();
  const overlayLevels = page.getByRole("list", { name: "Visible chart levels" });
  await expect(overlayLevels.getByText("PDH", { exact: false })).toHaveCount(1);
  await expect(overlayLevels.getByText("PWH", { exact: false })).toHaveCount(1);
  await page.getByRole("button", { name: "SESSIONS", exact: true }).click();
  await expect(overlayLevels.getByText("NSE SESSION HIGH", { exact: false })).toHaveCount(1);
  await page.getByRole("button", { name: "BOS / CHOCH", exact: true }).click();
  await expect(page.getByRole("list", { name: "BOS / CHOCH", exact: true }).getByRole("listitem").first()).toBeVisible();
  await page.getByRole("button", { name: "EQH / EQL", exact: true }).click();
  await expect(page.locator(".chart-overlay-status", { hasText: "Similar confirmed swing highs or lows" })).toBeVisible();
  await page.getByRole("button", { name: "LIQUIDITY", exact: true }).click();
  await expect(page.locator(".chart-overlay-status", { hasText: "Liquidity events" })).toBeVisible();
  await page.getByRole("button", { name: "BREAKOUTS", exact: true }).click();
  await expect(page.locator(".chart-overlay-status", { hasText: "Breakouts" })).toBeVisible();
  const timeframe = page.getByRole("combobox");
  const [frameResponse] = await Promise.all([
    page.waitForResponse((response) => response.url().includes("/candles/NIFTY?timeframe=15m") && response.ok()),
    timeframe.selectOption("15m"),
  ]);
  const selectedCandles = await frameResponse.json();
  expect(selectedCandles.length).toBeGreaterThan(0);
  expect(selectedCandles.every((c: { timeframe: string; source: string }) =>
    c.timeframe === "15m" && c.source === "upstox")).toBe(true);
  await expect(page.getByRole("heading", { name: "NIFTY ORB paper research" })).toBeVisible();
  const paperResponse = await page.request.get("/api/v1/options/orb-paper");
  expect(paperResponse.status()).toBe(200);
  const paper = await paperResponse.json();
  expect(paper.session).toMatch(/^\d{4}-\d{2}-\d{2}$/);
  await expect(page.locator(".orb-paper-result")).toContainText(paper.session);
  if (!paper.exit) expect(paper.gross_pnl).toBeNull();
  await page.getByRole("link", { name: "India intelligence" }).click();
  await expect(page.getByRole("heading", { name: "India intelligence", exact: true })).toBeVisible();
  expect((await page.request.get("/api/v1/india/state")).status()).toBe(200);
  await expect(page.getByLabel("NIFTY 50 confirmed structural levels")).toBeVisible();
  await expect(page.getByLabel("NIFTY Bank confirmed structural levels")).toBeVisible();
  const niftyStructure = await (await page.request.get("/api/v1/structure/NIFTY?timeframe=5m")).json();
  const levels = (niftyStructure.liquidity_levels ?? []) as { status: string; reference_price: string }[];
  const activeLevels = levels.filter((level) => ["ACTIVE", "RECLAIM_PENDING"].includes(level.status));
  const nearestAbove = activeLevels.filter((level) => Number(level.reference_price) >= Number(payload.value)).sort((a, b) => Number(a.reference_price) - Number(b.reference_price))[0];
  if (nearestAbove) {
    const expectedLevel = new Intl.NumberFormat("en-US", { style: "currency", currency: "INR", minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(Number(nearestAbove.reference_price));
    await expect(page.getByLabel("NIFTY 50 confirmed structural levels")).toContainText(expectedLevel);
  }
  expect((await page.request.get("/api/v1/setups/summary")).status()).toBe(200);
  await page.getByRole("link", { name: "Setup scanner" }).click();
  await expect(page.getByRole("heading", { name: "Setup scanner" })).toBeVisible();
  await expect(page.getByRole("button", { name: "INDIA", exact: true })).toHaveAttribute("aria-pressed", "true");
  await expect(page.getByRole("region", { name: "Confirmed price levels" })).toBeVisible();
  expect((await page.request.get("/api/v1/why-moved/NIFTY")).status()).toBe(200);
  expect((await page.request.get("/api/v1/gold/state")).status()).toBe(503);
  expect((await page.request.get("/api/v1/quotes/XAUUSD")).status()).toBe(503);
  await page.locator(".nav-more").evaluate((node: HTMLDetailsElement) => { node.open = true; });
  await page.getByRole("link", { name: "Why market moved" }).click();
  await expect(page.getByRole("heading", { name: "Why market moved", exact: true })).toBeVisible();
  await page.setViewportSize({ width: 390, height: 844 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  expect(pageErrors).toEqual([]);
});
