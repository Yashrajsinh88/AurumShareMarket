import { expect, test } from "@playwright/test";

test("authenticated deterministic-demo workspaces render through real routes", async ({ page }) => {
  await page.goto("/");
  await expect(
    page.getByRole("heading", { name: "Understand the market before you act." }),
  ).toBeVisible();
  await expect(page.getByRole("tab", { name: "Sign in" })).toHaveAttribute(
    "aria-selected",
    "true",
  );

  await page.getByRole("tab", { name: "Register" }).click();
  await expect(page.getByRole("heading", { name: "Create your workspace" })).toBeVisible();
  const uniqueEmail = `browser-smoke-${Date.now()}@example.com`;
  const localOnlyPassword = `Smoke-${Date.now()}-Aurum!`;
  await page.getByLabel("Email address").fill(uniqueEmail);
  await page.locator('input[name="password"]').fill(localOnlyPassword);
  await page.getByRole("button", { name: "Create secure account" }).click();

  await expect(page.getByRole("heading", { name: "Indian market" })).toBeVisible();
  await expect(page.getByText("DEMO DATA", { exact: true }).first()).toBeVisible();
  await expect(page.getByText("HISTORICAL", { exact: true }).first()).toBeVisible();

  const routes = [
    ["Gold intelligence", "Gold intelligence"],
    ["India intelligence", "India intelligence"],
    ["Setup scanner", "Setup scanner"],
    ["Alert center", "Alert center"],
    ["Why market moved", "Why market moved"],
    ["Ask Market AI", "Ask Market AI"],
    ["Data health", "Provider observability"],
  ] as const;
  for (const [linkName, heading] of routes) {
    if (["Gold intelligence", "Why market moved", "Ask Market AI", "Data health"].includes(linkName)) {
      await page.locator(".nav-more").evaluate((node: HTMLDetailsElement) => { node.open = true; });
    }
    await page.getByRole("link", { name: linkName }).click();
    await expect(page.getByRole("heading", { name: heading, exact: true })).toBeVisible();
    await expect(page.getByText("DEMO DATA", { exact: true }).first()).toBeVisible();
  }

  await expect(page.getByRole("heading", { name: "Production controls" })).toBeVisible();
  await expect(page.getByText("demo_replay", { exact: true }).first()).toBeVisible();
});
