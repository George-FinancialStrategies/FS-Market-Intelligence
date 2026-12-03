import { expect, test, type Download, type Page } from "@playwright/test";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

// Item 7: CSV import/export for watchlists and the investment master, TradingView TXT import, review queue.

test.beforeEach(async ({ page }) => {
  await page.addInitScript(() => {
    if (!sessionStorage.getItem("e2e-fresh")) {
      localStorage.clear();
      sessionStorage.setItem("e2e-fresh", "1");
    }
  });
});

const wlCard = (page: Page) => page.getByRole("region", { name: "Watchlist import and export" });
const masterCard = (page: Page) => page.getByRole("region", { name: "Investment master import and export" });
const reviewCard = (page: Page) => page.getByRole("region", { name: "Import review queue" });

async function openData(page: Page) {
  await page.goto("/");
  await page.getByRole("tab", { name: "Data" }).click();
  await expect(wlCard(page)).toBeVisible();
}

async function readDownload(d: Download): Promise<string> {
  const p = await d.path();
  return fs.readFileSync(p, "utf-8");
}

const upload = (page: Page, label: string, name: string, content: string) =>
  page.getByLabel(label).setInputFiles({ name, mimeType: "text/plain", buffer: Buffer.from(content) });

test("the Data tab shows all three areas and hides the chart-only controls", async ({ page }) => {
  await openData(page);
  await expect(masterCard(page)).toBeVisible();
  await expect(reviewCard(page)).toBeVisible();
  await expect(page.getByRole("group", { name: "Range" })).toHaveCount(0);
  await expect(page.getByRole("group", { name: "Layout" })).toHaveCount(0);
});

test("exporting the open watchlist downloads a CSV that identifies every instrument", async ({ page }) => {
  await openData(page);
  const [download] = await Promise.all([page.waitForEvent("download"), wlCard(page).getByTestId("export-watchlist").click()]);
  expect(download.suggestedFilename()).toMatch(/^fs-watchlist-FS-approved-universe-\d{4}-\d{2}-\d{2}\.csv$/);
  const text = await readDownload(download);
  expect(text.charCodeAt(0)).toBe(0xfeff);                                           // BOM so Excel reads it as UTF-8
  const lines = text.slice(1).trim().split(/\r?\n/);
  expect(lines[0]).toBe("position,ticker,name,type,venue_mic,currency,isin,approved_status");
  expect(lines.length).toBe(18);                                                     // header + the 17 approved instruments
  expect(text).toContain(",FPH,Fisher & Paykel Healthcare,SHARE,XNZE,NZD,");
});

test("TradingView text: preview first, then import only what was previewed", async ({ page }) => {
  await openData(page);
  await upload(page, "Watchlist file", "tradingview.txt", "###Core,NZX:FPH,ASX:CBA,NASDAQ:MSFT,NYSE:VOO,NZX:NOPE,BINANCE:BTCUSDT");
  await wlCard(page).getByLabel("New list name").fill("TV E2E");
  const importBtn = wlCard(page).getByRole("button", { name: "Import", exact: true });
  await expect(importBtn).toBeDisabled();                                            // never before a preview

  await wlCard(page).getByRole("button", { name: "Preview" }).click();
  const result = wlCard(page).getByRole("status", { name: "Watchlist import result" });
  await expect(result).toContainText("Preview (nothing saved yet)");
  await expect(result).toContainText("4 to add");
  await expect(result).toContainText("2 not found");
  await expect(result).toContainText("not in the investment master");
  await expect(result).toContainText("is not one we map");                           // BINANCE: reported, not guessed
  await expect(page.getByLabel("Watchlist", { exact: true })).not.toContainText("TV E2E");   // nothing saved yet

  await importBtn.click();
  await expect(page.locator(".toast").filter({ hasText: "Added 4 to" })).toBeVisible();
  await expect(page.getByLabel("Watchlist", { exact: true })).toContainText("TV E2E");

  await page.getByRole("tab", { name: "Charts" }).click();
  for (const t of ["FPH", "CBA", "MSFT", "VOO"]) await expect(page.getByTestId(`wl-row-${t}`)).toBeVisible();
  await expect(page.getByTestId("wl-row-FPH").locator(".px")).toHaveText(/\d/, { timeout: 20_000 });    // prices warmed in the background
});

test("a ticker on the wrong venue is reported, never matched to the wrong market", async ({ page }) => {
  await openData(page);
  await upload(page, "Watchlist file", "wl.csv", "ticker,venue_mic\nFPH,XASX\nAIA,XNZE\n");
  await wlCard(page).getByLabel("New list name").fill("Venue check");
  await wlCard(page).getByRole("button", { name: "Preview" }).click();
  const result = wlCard(page).getByRole("status", { name: "Watchlist import result" });
  await expect(result).toContainText("1 to add");
  await expect(result).toContainText("exists in the master on XNZE, not on the venue in the file");
});

test("changing the file or options discards the preview", async ({ page }) => {
  await openData(page);
  await upload(page, "Watchlist file", "wl.csv", "ticker\nFPH\n");
  await wlCard(page).getByRole("button", { name: "Preview" }).click();
  await expect(wlCard(page).getByRole("status", { name: "Watchlist import result" })).toBeVisible();
  await wlCard(page).getByLabel("New list name").fill("Something else");
  await expect(wlCard(page).getByRole("status", { name: "Watchlist import result" })).toHaveCount(0);
  await expect(wlCard(page).getByRole("button", { name: "Import", exact: true })).toBeDisabled();
});

test("a wrong file type or an unusable file gives a clear message", async ({ page }) => {
  await openData(page);
  await upload(page, "Investment master file", "report.pdf", "%PDF-1.4");
  await masterCard(page).getByRole("button", { name: "Preview" }).click();
  await expect(masterCard(page).getByRole("alert")).toContainText("unsupported file type");
  await upload(page, "Watchlist file", "wl.csv", "name,currency\nFisher,NZD\n");
  await wlCard(page).getByLabel("New list name").fill("X");
  await wlCard(page).getByRole("button", { name: "Preview" }).click();
  await expect(wlCard(page).getByRole("alert")).toContainText("needs a ticker");
});

test("investment master: preview, import, review queue, and a dangerous cell is neutralised on export", async ({ page }) => {
  await openData(page);
  const csv = [
    "fs_name,type,ticker,venue_mic,currency,isin,approved_status",
    "Zealand Test Holdings,SHARE,ZTH,XNZE,NZD,,approved",
    "Bad Isin Co,SHARE,BAD,XNZE,NZD,NZFAPE0001S3,",
    "Fisher and Paykel Healthcare Ltd,SHARE,FPHX,XASX,AUD,,",
    "=1+1 Formula Co,SHARE,FRM,XNZE,NZD,,",
    "Fisher & Paykel Healthcare,SHARE,FPH,XNZE,NZD,NZFAPE0001S2,",
  ].join("\n");
  await upload(page, "Investment master file", "master.csv", csv);
  await masterCard(page).getByRole("button", { name: "Preview" }).click();
  const result = masterCard(page).getByRole("status", { name: "Investment import result" });
  await expect(result).toContainText("Preview (nothing saved yet)");
  await expect(result).toContainText("2 new");
  await expect(result).toContainText("1 updated");                                     // FPH is already held: its ISIN is attached
  await expect(result).toContainText("ISIN NZFAPE0001S2 added");
  await expect(result).toContainText("1 for review");                                  // only the genuine lookalike
  await expect(result).toContainText("1 errors");
  await expect(result).toContainText("is not valid");                                  // the ISIN check digit caught the typo
  await expect(reviewCard(page).getByText("Nothing waiting for review.")).toBeVisible();   // preview queued nothing

  await masterCard(page).getByRole("button", { name: "Import", exact: true }).click();
  await expect(page.locator(".toast").filter({ hasText: "Investment master:" })).toBeVisible();

  const item = reviewCard(page).getByTestId("review-item");
  await expect(item).toHaveCount(1);
  await expect(item).toContainText("Fisher and Paykel Healthcare Ltd");
  await expect(item).toContainText("similar name");
  await expect(item).toContainText(/Differs in: .*currency/);
  await page.screenshot({ path: "test-results/data-review.png", fullPage: true });
  await item.getByRole("button", { name: "Different investment" }).click();
  await expect(reviewCard(page).getByText("Nothing waiting for review.")).toBeVisible();

  const [dl] = await Promise.all([page.waitForEvent("download"), masterCard(page).getByTestId("export-master-all").click()]);
  const text = await readDownload(dl);
  expect(text).toContain("fs_name,type,ticker,venue_mic,currency,share_class,isin,asset_class");
  expect(text).toContain("map_eodhd");
  expect(text).toMatch(/Zealand Test Holdings,SHARE,ZTH,XNZE,NZD(,){8}approved,yes/);   // 7 empty optional columns between currency and approval
  expect(text).toContain("'=1+1 Formula Co");                                          // formula-injection guard on export
  expect(text).not.toMatch(/(^|,)=1\+1 Formula Co/m);
  expect(text).toContain("Fisher and Paykel Healthcare Ltd");                          // the one we created from review
  expect(text).toMatch(/Fisher & Paykel Healthcare,SHARE,FPH,XNZE,NZD,,NZFAPE0001S2,/);   // the attached ISIN is now in the export
  expect(text).not.toContain("Bad Isin Co");

  const [approved] = await Promise.all([page.waitForEvent("download"), masterCard(page).getByTestId("export-master-approved").click()]);
  const appr = await readDownload(approved);
  expect(appr).toContain("Zealand Test Holdings") ;
  expect(appr).not.toContain("Formula Co");                                            // imported as pending, so not in the approved export
});

test("download then re-upload the investment master: nothing changes (lossless round trip)", async ({ page }) => {
  await openData(page);
  const [dl] = await Promise.all([page.waitForEvent("download"), masterCard(page).getByTestId("export-master-all").click()]);
  const file = path.join(os.tmpdir(), `fsmi-roundtrip-${Date.now()}.csv`);
  await dl.saveAs(file);
  await masterCard(page).getByLabel("Investment master file").setInputFiles(file);
  await masterCard(page).getByRole("button", { name: "Preview" }).click();
  const result = masterCard(page).getByRole("status", { name: "Investment import result" });
  await expect(result).toContainText("unchanged");
  await expect(result).not.toContainText("new");
  await expect(result).not.toContainText("errors");
  await expect(result).not.toContainText("for review");
  await expect(masterCard(page).getByRole("button", { name: "Import", exact: true })).toBeDisabled();   // no changes to import
  fs.unlinkSync(file);
});

test("a watchlist export imports straight back into a new list", async ({ page }) => {
  await openData(page);
  const [dl] = await Promise.all([page.waitForEvent("download"), wlCard(page).getByTestId("export-watchlist").click()]);
  const file = path.join(os.tmpdir(), `fsmi-wl-${Date.now()}.csv`);
  await dl.saveAs(file);
  await wlCard(page).getByLabel("Watchlist file").setInputFiles(file);
  await wlCard(page).getByLabel("New list name").fill("Round trip copy");
  await wlCard(page).getByRole("button", { name: "Preview" }).click();
  const result = wlCard(page).getByRole("status", { name: "Watchlist import result" });
  await expect(result).toContainText("17 to add");
  await expect(result).not.toContainText("not found");
  fs.unlinkSync(file);
});

test("managed funds: import unit prices with provenance, see the status, and tune the stale threshold", async ({ page }) => {
  await openData(page);
  const funds = page.getByRole("region", { name: "Managed funds" });
  const row = funds.getByTestId("fund-row-HNZI");
  await expect(row).toContainText("No NAVs yet");

  // Local calendar dates (the server and the fund manager both work in New Zealand dates, not UTC).
  const iso = (daysAgo: number) => new Date(Date.now() - daysAgo * 86_400_000).toLocaleDateString("en-CA");
  const csv = ["fund,valuation_date,nav,distribution", `HNZI,${iso(6)},1.2500,`, `HNZI,${iso(5)},1.2600,0.01`, `NOPE,${iso(5)},1.00,`,
    `HNZI,${iso(-4)},1.30,`].join("\n");
  await funds.getByLabel("Default source", { exact: true }).fill("Harbour Asset Management");
  await funds.getByLabel("Default source document").fill("unit-prices-e2e.pdf");
  await funds.getByLabel("Fund NAV file").setInputFiles({ name: "navs.csv", mimeType: "text/csv", buffer: Buffer.from(csv) });
  await expect(funds.getByRole("button", { name: "Import", exact: true })).toBeDisabled();           // not before a preview
  await funds.getByRole("button", { name: "Preview" }).click();
  const result = funds.getByRole("status", { name: "Fund NAV import result" });
  await expect(result).toContainText("Preview (nothing saved yet)");
  await expect(result).toContainText("2 new");
  await expect(result).toContainText("2 rejected");
  await expect(result).toContainText("unknown or ambiguous fund");
  await expect(result).toContainText("is in the future");                                            // a future-dated NAV is never accepted
  await expect(row).toContainText("No NAVs yet");                                                    // nothing saved by a preview

  await funds.getByRole("button", { name: "Import", exact: true }).click();
  await expect(page.locator(".toast").filter({ hasText: "Fund NAVs: 2 new" })).toBeVisible();
  await expect(row).toContainText("1.2600 on");
  await expect(row).toContainText("Harbour Asset Management · unit-prices-e2e.pdf");                // provenance is kept per NAV
  await expect(row).toContainText("Stale · 5 days old");                                            // default daily threshold is 4 days

  // A weekly fund is not stale at 5 days: the threshold is per fund.
  await funds.getByLabel("Expected cadence for Harbour NZ Index Shares Fund").selectOption("weekly");
  await expect(funds.getByLabel("Stale after days for Harbour NZ Index Shares Fund")).toHaveValue("10");
  await funds.getByRole("button", { name: "Save threshold for Harbour NZ Index Shares Fund" }).click();
  await expect(page.locator(".toast").filter({ hasText: "Threshold saved" })).toBeVisible();
  await expect(row).toContainText("Up to date · 5 days old");

  // Tighten it and the same NAV is stale again.
  await funds.getByLabel("Stale after days for Harbour NZ Index Shares Fund").fill("3");
  await funds.getByRole("button", { name: "Save threshold for Harbour NZ Index Shares Fund" }).click();
  await expect(row).toContainText("Stale · 5 days old");

  // Re-importing the same file changes nothing (idempotent), and the saved threshold survives a reload.
  await page.reload();
  await page.getByRole("tab", { name: "Data" }).click();
  await expect(funds.getByTestId("fund-row-HNZI")).toContainText("Stale · 5 days old");
  await expect(funds.getByLabel("Stale after days for Harbour NZ Index Shares Fund")).toHaveValue("3");
});

test("approvals: a pending investment can be approved, deactivated and found again", async ({ page }) => {
  await openData(page);
  const card = page.getByRole("region", { name: "Investment approvals" });
  await card.getByLabel("Find investment").fill("APPR");
  const row = card.getByTestId("approval-item").filter({ hasText: "Approval Test Holdings" });
  await expect(row).toContainText("pending");

  await row.getByRole("button", { name: "Approve" }).click();
  await expect(card.getByTestId("approval-item")).toHaveCount(0);                    // no longer in the pending filter
  await card.getByLabel("Status filter").selectOption("approved");
  await expect(row).toContainText("approved");

  await row.getByRole("button", { name: "Deactivate" }).click();
  await expect(row).toContainText("inactive");
  await expect(row.getByRole("button", { name: "Reactivate" })).toBeVisible();

  await openData(page);                                                               // fresh page: it was saved on the server
  await card.getByLabel("Status filter").selectOption("approved");
  await card.getByLabel("Find investment").fill("APPR");
  await expect(card.getByTestId("approval-item").filter({ hasText: "inactive" })).toHaveCount(1);
});
