import { expect, test, type Page } from "@playwright/test";

// Item 6: alerts. The e2e server seeds one rule that has genuinely fired (engine run, real bar + source timestamps).

test.beforeEach(async ({ page }) => {
  await page.addInitScript(() => {
    if (!sessionStorage.getItem("e2e-fresh")) {
      localStorage.clear();
      sessionStorage.setItem("e2e-fresh", "1");
    }
  });
});

const bell = (page: Page) => page.getByTestId("alerts-bell");
const unread = async (page: Page) => {
  const c = page.getByTestId("alerts-count");
  return (await c.count()) ? Number(await c.innerText()) : 0;
};
const panel = (page: Page) => page.getByRole("dialog", { name: "Alerts" });

test("the bell shows seeded alerts that really fired, with bar and source timestamps", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByTestId("alerts-count")).toBeVisible();
  const n = await unread(page);
  expect(n).toBeGreaterThanOrEqual(1);
  await expect(bell(page)).toHaveAttribute("aria-label", `Alerts, ${n} unread`);

  await bell(page).click();
  await expect(panel(page)).toBeVisible();
  const events = panel(page).getByTestId("alert-event");
  await expect(events).toHaveCount(n);
  const first = events.first();
  await expect(first).toContainText("FPH: Close");
  await expect(first).toContainText("is above 0.01");
  await expect(first).toContainText(/Bar .*2026/);
  await expect(first).toContainText("source as of");
  await expect(first).toContainText("fired");
  await page.screenshot({ path: "test-results/alerts-events.png" });
});

test("a new page load does not toast alerts that already existed", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByTestId("alerts-count")).toBeVisible();
  await page.waitForTimeout(500);
  await expect(page.locator(".toast")).toHaveCount(0);
});

test("the Rules tab shows the seeded rule as active", async ({ page }) => {
  await page.goto("/");
  await bell(page).click();
  await panel(page).getByRole("tab", { name: /Rules/ }).click();
  const rule = panel(page).getByTestId("alert-rule").filter({ hasText: "FPH" });
  await expect(rule).toContainText("Close is above 0.01");
  await expect(rule).toContainText("Active");
  await expect(rule).toContainText(/Last fired for bar/);
});

test("create an alert with A, preview it, and see it wait for the next completed bar", async ({ page }) => {
  await page.goto("/");
  await page.getByTestId("wl-row-CBA").click();
  await expect(page.getByTestId("chart-panel-0")).toHaveAttribute("data-symbol", "CBA");
  const before = await unread(page);

  await page.keyboard.press("a");
  const dialog = page.getByRole("dialog", { name: "New alert" });
  await expect(dialog).toBeVisible();
  await expect(dialog).toContainText("CBA");
  const create = dialog.getByRole("button", { name: "Create alert" });
  await expect(create).toBeDisabled();                                       // no price yet
  await expect(dialog).toContainText("Enter a price");

  await dialog.getByLabel("Level").fill("100");
  await expect(dialog.getByText("Close crosses above 100")).toBeVisible();
  await expect(create).toBeEnabled();
  await dialog.getByRole("button", { name: /Test against recent history/ }).click();
  const preview = dialog.getByRole("status", { name: "Preview" });
  await expect(preview).toContainText(/Would (not )?have fired/);
  await expect(preview).toContainText("will not report this history again");
  await create.click();
  await expect(dialog).toHaveCount(0);
  await expect(page.locator(".toast").filter({ hasText: "Alert created" })).toBeVisible();

  expect(await unread(page)).toBe(before);                                    // creating a rule never back-fires old bars
  await bell(page).click();
  await panel(page).getByRole("tab", { name: /Rules/ }).click();
  const rule = panel(page).getByTestId("alert-rule").filter({ hasText: "CBA" });
  await expect(rule).toContainText("Close crosses above 100");
  await expect(rule).toContainText("Waiting for the next completed bar");
  await expect(rule).toContainText(/Watching bars after/);

  await panel(page).getByRole("button", { name: "Check now" }).click();       // evaluating now must stay quiet: no new bar yet
  await expect(page.locator(".toast").filter({ hasText: /Checked \d+ alerts?/ })).toBeVisible();
  await expect(rule).toContainText("Waiting for the next completed bar");
  expect(await unread(page)).toBe(before);

  await rule.getByRole("button", { name: "Switch off" }).click();
  await expect(rule).toContainText("Switched off");
  await rule.getByRole("button", { name: "Switch on" }).click();
  await expect(rule).toContainText("Waiting for the next completed bar");

  page.once("dialog", (d) => d.accept());
  await rule.getByRole("button", { name: /Delete alert/ }).click();
  await expect(panel(page).getByTestId("alert-rule").filter({ hasText: "CBA" })).toHaveCount(0);
});

test("the dialog validates input in plain words and warns about stale data", async ({ page }) => {
  await page.goto("/");
  await page.getByTestId("wl-row-AIA").click();
  await page.keyboard.press("a");
  const dialog = page.getByRole("dialog", { name: "New alert" });
  await dialog.getByLabel("Alert type").selectOption("rsi");
  await dialog.getByLabel("Level").fill("150");
  await expect(dialog).toContainText("between 0 and 100");
  await expect(dialog.getByRole("button", { name: "Create alert" })).toBeDisabled();
  await dialog.getByLabel("Level").fill("30");
  await dialog.getByLabel("Direction").selectOption("below");
  await expect(dialog.getByText("RSI(14) crosses below 30")).toBeVisible();

  await dialog.getByLabel("Alert type").selectOption("ma_cross");
  await expect(dialog.getByText("SMA(50) crosses below SMA(200)")).toBeVisible();   // direction chosen earlier is kept
  await expect(dialog.getByText(/Every day while it stays there/)).toHaveCount(0);   // a crossover is only meaningful as a crossing
  await dialog.getByLabel("Fast period").fill("300");
  await expect(dialog).toContainText("Fast period must be shorter than slow period");

  await expect(dialog.getByRole("note")).toHaveCount(0);
  await dialog.getByLabel(/Still alert when the data is stale/).check();
  await expect(dialog.getByRole("note")).toContainText("removes that protection");

  await page.keyboard.press("Escape");
  await expect(dialog).toHaveCount(0);
});

test("acknowledging events lowers the bell, and Acknowledge all clears it", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByTestId("alerts-count")).toBeVisible();
  const n = await unread(page);
  await bell(page).click();
  await panel(page).getByTestId("alert-event").first().getByRole("button", { name: "Acknowledge" }).click();
  await expect.poll(() => unread(page)).toBe(n - 1);
  await panel(page).getByRole("button", { name: "Acknowledge all" }).click();
  await expect(page.getByTestId("alerts-count")).toHaveCount(0);
  await expect(panel(page).getByText("No unacknowledged alerts.")).toBeVisible();
  await panel(page).getByLabel(/Show acknowledged/).check();
  await expect(panel(page).getByTestId("alert-event")).toHaveCount(n);       // nothing was lost, just acknowledged
  await expect(bell(page)).toHaveAttribute("aria-label", "Alerts");
});

test("an event opens its instrument on the chart and Escape closes the drawer", async ({ page }) => {
  await page.goto("/");
  await page.getByTestId("wl-row-CBA").click();
  await expect(page.getByTestId("chart-panel-0")).toHaveAttribute("data-symbol", "CBA");
  await bell(page).click();
  await panel(page).getByLabel(/Show acknowledged/).check();
  await panel(page).getByRole("button", { name: "Open FPH" }).first().click();
  await expect(panel(page)).toHaveCount(0);
  await expect(page.getByTestId("chart-panel-0")).toHaveAttribute("data-symbol", "FPH");
  await bell(page).click();
  await expect(panel(page)).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(panel(page)).toHaveCount(0);
});

test("A does nothing in the compare view or while typing", async ({ page }) => {
  await page.goto("/");
  await page.getByTestId("wl-row-FPH").click();
  await page.getByRole("tab", { name: "Compare" }).click();
  await page.keyboard.press("a");
  await expect(page.getByRole("dialog", { name: "New alert" })).toHaveCount(0);
  await page.getByRole("tab", { name: "Charts" }).click();
  await page.keyboard.press("Control+k");
  await page.getByPlaceholder("Ticker, name or ISIN").fill("a");
  await expect(page.getByRole("dialog", { name: "New alert" })).toHaveCount(0);
});

test("Notifications tab: desktop switch is available, email says it is not set up on this server", async ({ page }) => {
  await page.goto("/");
  await bell(page).click();
  await panel(page).getByRole("tab", { name: "Notifications" }).click();
  const tab = panel(page).getByTestId("notification-settings");
  await expect(tab.getByText(/Email is not set up on this server/)).toBeVisible();      // the e2e server has no mail settings
  await expect(tab.getByLabel("Email address")).toBeDisabled();
  await expect(tab.getByRole("button", { name: "Switch email on" })).toBeDisabled();
  await expect(tab.getByLabel(/Show desktop notifications/)).toBeVisible();
  await expect(tab.getByLabel(/Show desktop notifications/)).not.toBeChecked();
});

test("a weekly alert says so in the dialog and in the rules list", async ({ page }) => {
  await page.goto("/");
  await page.getByTestId("wl-row-CBA").click();
  await expect(page.getByTestId("chart-panel-0")).toHaveAttribute("data-symbol", "CBA");
  await page.keyboard.press("a");
  const dialog = page.getByRole("dialog", { name: "New alert" });
  await dialog.getByLabel("Level").fill("100");
  await dialog.getByLabel("Check on").selectOption("W");
  await expect(dialog).toContainText("Checked once a week");
  await dialog.getByRole("button", { name: /Test against recent history/ }).click();
  await expect(dialog.getByRole("status", { name: "Preview" })).toContainText("weeks");
  await dialog.getByRole("button", { name: "Create alert" }).click();
  await expect(page.locator(".toast").filter({ hasText: "next completed week" })).toBeVisible();
  await bell(page).click();
  await panel(page).getByRole("tab", { name: /Rules/ }).click();
  const rule = panel(page).getByTestId("alert-rule").filter({ hasText: "weekly bars" });
  await expect(rule).toContainText("CBA");
  page.once("dialog", (d) => d.accept());
  await rule.getByRole("button", { name: /Delete alert/ }).click();
  await expect(panel(page).getByTestId("alert-rule").filter({ hasText: "weekly bars" })).toHaveCount(0);
});
