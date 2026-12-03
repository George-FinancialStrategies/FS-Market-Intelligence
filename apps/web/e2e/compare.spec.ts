import { expect, test, type Page } from "@playwright/test";

// Checkpoint 3: comparison view (indexed to 100 + returns/risk table), data-quality badges, TradingView links.

test.beforeEach(async ({ page }) => {
  await page.addInitScript(() => {
    if (!sessionStorage.getItem("e2e-fresh")) {
      localStorage.clear();
      sessionStorage.setItem("e2e-fresh", "1");
    }
  });
});

async function addViaSearch(page: Page, query: string, ticker: string) {
  await page.keyboard.press("Control+k");
  const box = page.getByPlaceholder("Ticker, name or ISIN");
  await expect(box).toBeFocused();
  await box.fill(query);
  await expect(page.locator("#palette-results [role=option]").first()).toContainText(ticker);
  await page.keyboard.press("Enter");
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await expect(page.getByTestId("cmp-chip").filter({ hasText: ticker })).toBeVisible();
}

async function openThree(page: Page) {
  await page.goto("/");
  await page.getByRole("tab", { name: "Compare" }).click();
  await expect(page.getByText(/No investments chosen/)).toBeVisible();
  await addViaSearch(page, "fph", "FPH");
  await addViaSearch(page, "cba", "CBA");
  await addViaSearch(page, "voo", "VOO");
  await expect(page.getByTestId("compare-chart")).toHaveAttribute("data-series-count", "3");
  await expect(page.getByTestId("compare-table")).toBeVisible();
  await expect(page.getByText("Updating…")).toHaveCount(0);
}

const cell = (page: Page, ticker: string, col: string) => page.getByTestId(`compare-row-${ticker}`).locator(`[data-col=${col}]`);
const pct = async (page: Page, ticker: string, col: string) => parseFloat(((await cell(page, ticker, col).innerText()).replace("%", "").replace("+", "")));

test("three investments: all series start at exactly 100 and every row carries quality badges", async ({ page }) => {
  await openThree(page);
  const chart = page.getByTestId("compare-chart");
  await expect(chart.locator("canvas").first()).toBeVisible();
  const starts = ((await chart.getAttribute("data-start-values")) ?? "").split(",").map(Number);
  expect(starts).toEqual([100, 100, 100]);                                  // rebased to exactly 100 on the common date
  // Three markets with different holidays: closed days must not show up as breaks in the lines.
  await expect(chart).toHaveAttribute("data-break-count", "0");
  await expect(chart).toHaveAttribute("data-basis", "total");
  await expect(chart).toHaveAttribute("data-currency", "local");

  await expect(page.getByTestId(/compare-row-/)).toHaveCount(3);
  for (const t of ["FPH", "CBA", "VOO"]) {
    const row = page.getByTestId(`compare-row-${t}`);
    await expect(row.getByTestId("badge-freshness")).toContainText("Up to date");
    await expect(row.getByTestId("badge-licence")).toContainText("Synthetic fixture data");
    await expect(row.getByTestId("badge-updated")).toContainText("Updated");
    for (const col of ["price_return", "total_return", "volatility", "max_drawdown"]) {
      await expect(cell(page, t, col)).toHaveText(/\d/);
    }
  }
  expect(await pct(page, "FPH", "total_return")).toBeGreaterThan(await pct(page, "FPH", "price_return"));   // dividends reinvested
  expect(await pct(page, "FPH", "max_drawdown")).toBeLessThan(0);
  // A 1Y window now annualises (it is a few weekend days short of 365.25 but still a year of data).
  await expect(cell(page, "FPH", "annualised_return")).toHaveText(/\d/);
  await expect(page.getByText(/Indexed to 100 on/)).toBeVisible();
  await page.screenshot({ path: "test-results/checkpoint3-compare.png", fullPage: true });
});

test("TradingView links are plain external links to the right public symbols", async ({ page }) => {
  await openThree(page);
  const expected: Record<string, string> = { FPH: "NZX%3AFPH", CBA: "ASX%3ACBA", VOO: "AMEX%3AVOO" };
  for (const [t, sym] of Object.entries(expected)) {
    const a = page.getByTestId(`compare-row-${t}`).getByTestId("tv-link");
    await expect(a).toHaveAttribute("href", new RegExp(`^https://www\\.tradingview\\.com/chart/\\?symbol=${sym}$`));
    await expect(a).toHaveAttribute("target", "_blank");
    await expect(a).toHaveAttribute("rel", /noopener/);
  }
});

test("NZD view converts foreign series through the stored FX pair and says so", async ({ page }) => {
  await openThree(page);
  const localCba = await pct(page, "CBA", "total_return");
  const localFph = await pct(page, "FPH", "total_return");
  await page.getByRole("group", { name: "Currency" }).getByRole("button", { name: "NZD" }).click();
  await expect(page.getByTestId("compare-chart")).toHaveAttribute("data-currency", "NZD");
  await expect(page.getByTestId("compare-row-CBA").getByText("Converted via NZD/AUD")).toBeVisible();
  await expect(page.getByTestId("compare-row-VOO").getByText("Converted via NZD/USD")).toBeVisible();
  await expect(page.getByTestId("compare-row-FPH").getByText(/Converted via/)).toHaveCount(0);   // already NZD
  await expect.poll(() => pct(page, "CBA", "total_return")).not.toBe(localCba);                   // FX moves the return
  expect(await pct(page, "FPH", "total_return")).toBeCloseTo(localFph, 1);                         // NZD asset unchanged
  const starts = ((await page.getByTestId("compare-chart").getAttribute("data-start-values")) ?? "").split(",").map(Number);
  expect(starts).toEqual([100, 100, 100]);
  await page.getByRole("group", { name: "Currency" }).getByRole("button", { name: "Local" }).click();
  await expect(page.getByTestId("compare-chart")).toHaveAttribute("data-currency", "local");
});

test("basis toggle switches the charted return and the marker in the table header", async ({ page }) => {
  await openThree(page);
  await expect(page.getByTestId("compare-table").getByRole("button", { name: /Total return ●/ })).toBeVisible();
  await page.getByRole("group", { name: "Basis" }).getByRole("button", { name: "Price return" }).click();
  await expect(page.getByTestId("compare-chart")).toHaveAttribute("data-basis", "price");
  await expect(page.getByTestId("compare-table").getByRole("button", { name: /Price return ●/ })).toBeVisible();
});

test("changing the range rebases the whole comparison to 100 at the new start", async ({ page }) => {
  await openThree(page);
  const chart = page.getByTestId("compare-chart");
  const before = (await chart.getAttribute("data-base-date"))!;
  await page.getByRole("group", { name: "Range" }).getByRole("button", { name: "3M" }).click();
  await expect.poll(async () => await chart.getAttribute("data-base-date")).not.toBe(before);
  const base = (await chart.getAttribute("data-base-date"))!;
  const daysAgo = (Date.now() - Date.parse(base)) / 86_400_000;
  expect(daysAgo).toBeGreaterThan(80);
  expect(daysAgo).toBeLessThan(100);
  expect(((await chart.getAttribute("data-start-values")) ?? "").split(",").map(Number)).toEqual([100, 100, 100]);
});

test("column headers sort the table", async ({ page }) => {
  await openThree(page);
  const order = async () => (await page.getByTestId(/compare-row-/).evaluateAll((els) => els.map((e) => e.getAttribute("data-testid")!.replace("compare-row-", ""))));
  const byTotal = async () => Promise.all((await order()).map((t) => pct(page, t, "total_return")));
  let v = await byTotal();
  expect(v).toEqual([...v].sort((a, b) => b - a));                          // default: best total return first
  const table = page.getByTestId("compare-table");
  await table.getByRole("button", { name: /Total return/ }).click();
  v = await byTotal();
  expect(v).toEqual([...v].sort((a, b) => a - b));
  await table.getByRole("button", { name: /Investment/ }).click();
  expect(await order()).toEqual(["CBA", "FPH", "VOO"]);
});

test("remove an investment; the view and choices survive a reload", async ({ page }) => {
  await openThree(page);
  await page.getByRole("button", { name: "Remove VOO from comparison" }).click();
  await expect(page.getByTestId("compare-chart")).toHaveAttribute("data-series-count", "2");
  await page.reload();
  await expect(page.getByRole("tab", { name: "Compare" })).toHaveAttribute("aria-selected", "true");
  await expect(page.getByTestId("cmp-chip")).toHaveCount(2);
  await expect(page.getByTestId("compare-chart")).toHaveAttribute("data-series-count", "2");
});

test("C toggles views, the watchlist adds to the comparison, and the chart view shows TradingView links", async ({ page }) => {
  await page.goto("/");
  await page.getByTestId("wl-row-FPH").click();
  await expect(page.getByTestId("chart-panel-0")).toHaveAttribute("data-symbol", "FPH");
  await expect(page.getByTestId("chart-panel-0").getByTestId("tv-link")).toHaveAttribute("href", /symbol=NZX%3AFPH$/);
  await expect(page.getByTestId("wl-row-CBA").getByTestId("tv-link")).toHaveAttribute("href", /symbol=ASX%3ACBA$/);

  await page.keyboard.press("c");                                           // compare view, seeded with what was on screen
  await expect(page.getByRole("tab", { name: "Compare" })).toHaveAttribute("aria-selected", "true");
  await expect(page.getByTestId("cmp-chip").filter({ hasText: "FPH" })).toBeVisible();
  await page.getByTestId("wl-row-AIA").click();                              // clicking a watchlist row adds it here
  await expect(page.getByTestId("cmp-chip").filter({ hasText: "AIA" })).toBeVisible();
  await expect(page.getByTestId("compare-chart")).toHaveAttribute("data-series-count", "2");

  await page.keyboard.press("c");
  await expect(page.getByRole("tab", { name: "Charts" })).toHaveAttribute("aria-selected", "true");
  await expect(page.getByTestId("chart-grid")).toBeVisible();
});

test("a single series still works and a stale or empty selection never crashes the view", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("tab", { name: "Compare" }).click();
  await addViaSearch(page, "aia", "AIA");
  await expect(page.getByTestId("compare-chart")).toHaveAttribute("data-series-count", "1");
  await page.getByRole("button", { name: "Remove AIA from comparison" }).click();
  await expect(page.getByText(/No investments chosen/)).toBeVisible();
  await expect(page.getByTestId("compare-chart")).toHaveCount(0);
});
