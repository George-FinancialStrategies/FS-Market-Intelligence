import { expect, test } from "@playwright/test";

// Checkpoint 1: shell, search, watchlists and a single chart with indicators.

/** Open the palette, search, wait for the result to actually arrive, then open it with Enter. */
async function openViaSearch(page: import("@playwright/test").Page, query: string, expectTicker: string) {
  await page.keyboard.press("Control+k");
  const box = page.getByPlaceholder("Ticker, name or ISIN");
  await expect(box).toBeFocused();
  await box.fill(query);
  await expect(page.locator("#palette-results [role=option]").first()).toContainText(expectTicker);
  await page.keyboard.press("Enter");
  await expect(page.getByRole("dialog")).toHaveCount(0);
}

test.beforeEach(async ({ page }) => {
  // Start each test clean, but only once per tab so a reload keeps what the test just saved.
  await page.addInitScript(() => {
    if (!sessionStorage.getItem("e2e-fresh")) {
      localStorage.clear();
      sessionStorage.setItem("e2e-fresh", "1");
    }
  });
});

test("shows the fixture-data banner and a populated approved group", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  page.on("console", (m) => m.type() === "error" && errors.push(m.text()));
  await page.goto("/");
  await expect(page.getByRole("alert").first()).toContainText("not market data");
  await expect(page.getByText("Approved group · shared")).toBeVisible();
  const row = page.getByTestId("wl-row-FPH");
  await expect(row).toBeVisible();
  await expect(row.locator(".dot.ok")).toBeVisible();            // warmed cache: fresh, not "no data"
  await expect(row.locator(".px")).toHaveText(/\d/);
  await expect(row.locator(".chg")).toHaveText(/%/);
  expect(errors).toEqual([]);
});

test("Ctrl+K search opens an instrument and renders a chart with data-quality badges", async ({ page }) => {
  await page.goto("/");
  await openViaSearch(page, "cba", "CBA");
  await expect(page.getByRole("heading", { name: /CBA/ })).toBeVisible();
  await expect(page.locator("[data-testid=chart-0] canvas").first()).toBeVisible();
  const quality = page.getByRole("status", { name: "Data quality" });
  await expect(quality.getByTestId("badge-freshness")).toContainText("Up to date");
  await expect(quality.getByTestId("badge-licence")).toContainText("Synthetic fixture data");
  await expect(quality.getByTestId("badge-updated")).toContainText("Updated");
  await page.screenshot({ path: "test-results/checkpoint1-chart.png" });
});

test("indicator chips add panes and timeframe keys switch the timeframe", async ({ page }) => {
  await page.goto("/");
  await page.getByTestId("wl-row-FPH").click();
  const chart = page.getByTestId("chart-0");
  await expect(chart.locator("canvas").first()).toBeVisible();
  const before = await chart.locator("canvas").count();
  await page.getByRole("button", { name: "MACD" }).click();
  await page.getByRole("button", { name: "ATR 14" }).click();
  await expect(page.getByRole("button", { name: "MACD" })).toHaveAttribute("aria-pressed", "true");
  await expect.poll(async () => chart.locator("canvas").count()).toBeGreaterThan(before);

  await page.keyboard.press("w");
  await expect(page.getByRole("button", { name: "W", exact: true })).toHaveClass(/on/);
  await expect(page.getByTestId("badge-freshness")).toContainText("Up to date");
  await page.keyboard.press("m");
  await expect(page.getByRole("button", { name: "M", exact: true })).toHaveClass(/on/);
});

test("arrow keys step through the watchlist and the selection survives a reload", async ({ page }) => {
  await page.goto("/");
  await page.getByTestId("wl-row-FPH").click();
  await page.keyboard.press("ArrowDown");
  const sel = page.locator(".wl-items li.sel");
  await expect(sel).toHaveCount(1);
  await expect(sel).not.toContainText("FPH");
  const picked = (await sel.locator(".sym").innerText()).trim();
  await page.reload();
  await expect(page.getByRole("heading", { name: new RegExp(picked) })).toBeVisible();
});

test("personal watchlist: create, add from the chart, remove", async ({ page }) => {
  await page.goto("/");
  await page.getByLabel("New watchlist").click();
  await page.getByPlaceholder("New list name").fill("NZ core");
  await page.keyboard.press("Enter");
  await expect(page.getByLabel("Watchlist", { exact: true })).toContainText("NZ core");
  await openViaSearch(page, "aia", "AIA");
  await page.getByRole("button", { name: "＋ Watchlist" }).click();
  await expect(page.getByTestId("wl-row-AIA")).toBeVisible();
  await page.getByLabel("Remove AIA").click({ force: true });
  await expect(page.getByTestId("wl-row-AIA")).toHaveCount(0);
});

test("screenshot: full workspace with all panes (visual check)", async ({ page }) => {
  await page.goto("/");
  await page.getByTestId("wl-row-FPH").click();
  await page.getByRole("button", { name: "MACD" }).click();
  await page.getByRole("button", { name: "Bollinger" }).click();
  await expect(page.getByRole("status", { name: "Data quality" }).getByTestId("badge-freshness")).toContainText("Up to date");
  await page.waitForTimeout(800);
  await page.screenshot({ path: "test-results/checkpoint1-full.png" });
});
