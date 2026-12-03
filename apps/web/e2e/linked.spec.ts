import { expect, test, type Page } from "@playwright/test";

// Checkpoint 2: 1/2/4 layouts with linked symbol, timeframe and crosshair, plus saved layouts.

test.beforeEach(async ({ page }) => {
  await page.addInitScript(() => {
    if (!sessionStorage.getItem("e2e-fresh")) {
      localStorage.clear();
      sessionStorage.setItem("e2e-fresh", "1");
    }
  });
});

const panel = (page: Page, i: number) => page.getByTestId(`chart-panel-${i}`);
const chart = (page: Page, i: number) => page.getByTestId(`chart-${i}`);
const crosshair = async (page: Page, i: number) => (await chart(page, i).getAttribute("data-crosshair")) ?? "";

async function ready(page: Page, count: number, symbol: string) {
  for (let i = 0; i < count; i++) {
    await expect(panel(page, i)).toHaveAttribute("data-symbol", symbol);
    await expect(chart(page, i).locator("canvas").first()).toBeVisible();
    await expect(panel(page, i).getByText("Loading…")).toHaveCount(0);
  }
}

async function hover(page: Page, i: number, fx = 0.5, fy = 0.3) {
  const box = (await chart(page, i).boundingBox())!;
  await page.mouse.move(box.x + box.width * 0.2, box.y + box.height * fy);
  await page.mouse.move(box.x + box.width * fx, box.y + box.height * fy, { steps: 6 });
}

test("number keys switch between 1, 2 and 4 panels, and typing a digit in search does not", async ({ page }) => {
  await page.goto("/");
  await page.getByTestId("wl-row-FPH").click();
  await expect(page.getByTestId("chart-grid")).toHaveAttribute("data-layout", "1");
  await page.keyboard.press("2");
  await expect(page.getByTestId("chart-grid")).toHaveAttribute("data-layout", "2");
  await expect(page.locator("[data-testid^=chart-panel-]")).toHaveCount(2);
  await page.keyboard.press("4");
  await expect(page.locator("[data-testid^=chart-panel-]")).toHaveCount(4);
  await page.keyboard.press("1");
  await expect(page.locator("[data-testid^=chart-panel-]")).toHaveCount(1);

  await page.keyboard.press("Control+k");
  await page.getByPlaceholder("Ticker, name or ISIN").fill("4");
  await expect(page.getByTestId("chart-grid")).toHaveAttribute("data-layout", "1");   // typed, not a shortcut
  await page.keyboard.press("Escape");
});

test("linked symbol: choosing an investment changes every panel; unlinked changes only the active one", async ({ page }) => {
  await page.goto("/");
  await page.getByTestId("wl-row-FPH").click();
  await page.keyboard.press("4");
  await ready(page, 4, "FPH");

  await page.getByTestId("wl-row-CBA").click();
  await ready(page, 4, "CBA");                                   // every panel followed

  await page.getByRole("button", { name: "Symbol" }).click();    // unlink
  await expect(page.getByRole("button", { name: "Symbol" })).toHaveAttribute("aria-pressed", "false");
  await panel(page, 2).getByRole("heading").click();             // make panel 3 active
  await page.getByTestId("wl-row-AIA").click();
  await expect(panel(page, 2)).toHaveAttribute("data-symbol", "AIA");
  for (const i of [0, 1, 3]) await expect(panel(page, i)).toHaveAttribute("data-symbol", "CBA");

  await page.getByRole("button", { name: "Symbol" }).click();    // relink: everything snaps to the active panel
  for (const i of [0, 1, 2, 3]) await expect(panel(page, i)).toHaveAttribute("data-symbol", "AIA");
});

test("timeframes are independent by default and follow each other when linked", async ({ page }) => {
  await page.goto("/");
  await page.getByTestId("wl-row-FPH").click();
  await page.keyboard.press("2");
  await ready(page, 2, "FPH");
  await expect(panel(page, 0)).toHaveAttribute("data-timeframe", "1d");
  await expect(panel(page, 1)).toHaveAttribute("data-timeframe", "1w");   // sensible multi-timeframe default

  await panel(page, 1).getByRole("heading").click();
  await page.keyboard.press("m");                                          // applies to the active panel only
  await expect(panel(page, 1)).toHaveAttribute("data-timeframe", "1mo");
  await expect(panel(page, 0)).toHaveAttribute("data-timeframe", "1d");

  await page.getByRole("button", { name: "Timeframe" }).click();           // link: snaps to the active panel
  await expect(panel(page, 0)).toHaveAttribute("data-timeframe", "1mo");
  await panel(page, 0).getByRole("button", { name: "W", exact: true }).click();
  await expect(panel(page, 1)).toHaveAttribute("data-timeframe", "1w");    // and now moves together
});

test("linked crosshair: hovering one chart shows the same date on the other (daily vs weekly)", async ({ page }) => {
  await page.goto("/");
  await page.getByTestId("wl-row-FPH").click();
  await page.keyboard.press("2");
  await ready(page, 2, "FPH");
  await expect(panel(page, 1)).toHaveAttribute("data-timeframe", "1w");
  expect(await crosshair(page, 0)).toBe("");
  expect(await crosshair(page, 1)).toBe("");

  await hover(page, 0);
  await expect.poll(() => crosshair(page, 0)).toMatch(/^\d{4}-\d{2}-\d{2}$/);
  await expect.poll(() => crosshair(page, 1)).toMatch(/^\d{4}-\d{2}-\d{2}$/);
  const daily = await crosshair(page, 0);
  const weekly = await crosshair(page, 1);
  expect(weekly <= daily).toBe(true);                                          // the weekly bar containing that day
  const gap = (Date.parse(daily) - Date.parse(weekly)) / 86_400_000;
  expect(gap).toBeGreaterThanOrEqual(0);
  expect(gap).toBeLessThan(7);

  await hover(page, 0, 0.8);                                                   // moves with the pointer
  await expect.poll(() => crosshair(page, 0)).not.toBe(daily);
  await expect.poll(async () => (await crosshair(page, 1)) >= weekly).toBe(true);

  await hover(page, 1, 0.4);                                                   // and works from the other panel
  await expect.poll(() => crosshair(page, 1)).toMatch(/^\d{4}/);
  const w2 = await crosshair(page, 1);
  await expect.poll(async () => { const d = await crosshair(page, 0); return d >= w2 && Date.parse(d) - Date.parse(w2) < 7 * 86_400_000; }).toBe(true);

  await page.mouse.move(5, 5);                                                 // leaving clears both
  await expect.poll(() => crosshair(page, 0)).toBe("");
  await expect.poll(() => crosshair(page, 1)).toBe("");
});

test("crosshair link can be switched off", async ({ page }) => {
  await page.goto("/");
  await page.getByTestId("wl-row-FPH").click();
  await page.keyboard.press("2");
  await ready(page, 2, "FPH");
  await page.getByRole("button", { name: "Crosshair" }).click();
  await expect(page.getByRole("button", { name: "Crosshair" })).toHaveAttribute("aria-pressed", "false");
  await hover(page, 0);
  await expect.poll(() => crosshair(page, 0)).toMatch(/^\d{4}/);
  await page.waitForTimeout(300);
  expect(await crosshair(page, 1)).toBe("");
});

test("four linked panels all follow one crosshair", async ({ page }) => {
  await page.goto("/");
  await page.getByTestId("wl-row-CBA").click();
  await page.keyboard.press("4");
  await ready(page, 4, "CBA");
  await hover(page, 3, 0.6);
  for (const i of [0, 1, 2]) await expect.poll(() => crosshair(page, i)).toMatch(/^\d{4}-\d{2}-\d{2}$/);
  await page.screenshot({ path: "test-results/checkpoint2-four-up.png" });
});

test("saved layouts: save, survive a cleared browser, load, update, privacy and delete", async ({ page, request }) => {
  const name = `E2E layout ${Date.now()}`;
  await page.goto("/");
  await page.getByTestId("wl-row-FPH").click();
  await page.keyboard.press("2");
  await ready(page, 2, "FPH");
  await panel(page, 1).getByRole("heading").click();
  await page.keyboard.press("m");
  await page.getByRole("button", { name: "Crosshair" }).click();              // unlink crosshair so we can see it restored
  await page.getByRole("button", { name: "5Y" }).click();

  await page.getByTestId("layouts-button").click();
  await page.getByLabel("Layout name").fill(name);
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await expect(page.getByTestId("layouts-button")).toContainText(name);
  await page.keyboard.press("Escape");

  // Server-side, per user: wipe browser state completely, then load it back.
  await page.evaluate(() => localStorage.clear());
  await page.reload();
  await expect(page.getByTestId("chart-grid")).toHaveAttribute("data-layout", "1");
  await page.getByTestId("layouts-button").click();
  await page.getByRole("dialog", { name: "Saved layouts" }).getByText(name).click();
  await expect(page.getByTestId("chart-grid")).toHaveAttribute("data-layout", "2");
  await ready(page, 2, "FPH");
  await expect(panel(page, 1)).toHaveAttribute("data-timeframe", "1mo");
  await expect(page.getByRole("button", { name: "Crosshair" })).toHaveAttribute("aria-pressed", "false");
  await expect(page.getByRole("button", { name: "5Y" })).toHaveClass(/on/);

  // update the loaded layout and confirm the server stored it
  await page.keyboard.press("4");
  await page.getByTestId("layouts-button").click();
  await page.getByRole("button", { name: /^Update/ }).click();
  await expect.poll(async () => {
    const list = await (await request.get("/api/layouts", { headers: { "x-fs-user": "e2e" } })).json();
    return list.find((l: { name: string }) => l.name === name)?.panel_count;
  }).toBe(4);

  // another user cannot see it
  const other = await (await request.get("/api/layouts", { headers: { "x-fs-user": "someone-else" } })).json();
  expect(other.map((l: { name: string }) => l.name)).not.toContain(name);

  // delete it
  page.once("dialog", (d) => d.accept());
  await page.getByTestId("layouts-button").click();
  await page.getByLabel(`Delete layout ${name}`).click();
  await expect(page.getByRole("dialog", { name: "Saved layouts" }).getByText(name)).toHaveCount(0);
});
