import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { FundImportReport, FundRow, FundsResponse } from "../../api/types";
import { WorkspaceProvider } from "../../state/workspace";
import { FundNavs, fundStatusBadge } from "./FundNavs";

vi.mock("../../api/client", () => ({
  api: { funds: vi.fn(), importFundNavs: vi.fn(), setFundPolicy: vi.fn() },
  ApiError: class extends Error {},
}));
import { api } from "../../api/client";
const m = vi.mocked(api);

const fund = (over: Partial<FundRow> = {}): FundRow => ({
  id: "f1", ticker: "HNZI", name: "Harbour NZ Index Shares Fund", currency: "NZD", manager: "Harbour", approved_status: "approved", nav_count: 2,
  last: { valuation_date: "2026-11-30", nav: 1.26, source: "Harbour", source_document: "unit-prices.pdf" },
  freshness: { status: "fresh", last_valuation_date: "2026-11-30", age_days: 2, stale_after_days: 4, cadence: "daily", is_stale: false },
  policy_is_explicit: false, ...over,
});

const response = (funds: FundRow[], canEdit = true): FundsResponse => ({
  can_edit: canEdit, default_stale_days: { daily: 4, weekly: 10, monthly: 40, quarterly: 100 }, funds,
});

const report = (over: Partial<FundImportReport> = {}): FundImportReport => ({
  dry_run: true, total: 3, inserted: 2, updated: 0, unchanged: 0, rejected: [{ line: 4, reason: "unknown or ambiguous fund 'NOPE'" }], ...over,
});

const mount = () => render(<WorkspaceProvider><FundNavs /></WorkspaceProvider>);
const csv = () => new File(["fund,valuation_date,nav\nHNZI,2026-11-30,1.26\n"], "navs.csv", { type: "text/csv" });

beforeEach(() => { localStorage.clear(); vi.clearAllMocks(); m.funds.mockResolvedValue(response([fund()])); });
afterEach(cleanup);

describe("fundStatusBadge", () => {
  it("never shows a fund without NAVs as fine", () => {
    const b = fundStatusBadge(fund({ last: null, freshness: { status: "no_data", last_valuation_date: null, age_days: null, stale_after_days: 4, cadence: "daily", is_stale: true } }));
    expect([b.tone, b.label]).toEqual(["bad", "No NAVs yet"]);
  });
  it("reports age against the fund's own threshold", () => {
    expect(fundStatusBadge(fund()).label).toBe("Up to date · 2 days old");
    const stale = fundStatusBadge(fund({ freshness: { status: "stale", last_valuation_date: "2026-11-20", age_days: 12, stale_after_days: 10, cadence: "weekly", is_stale: true } }));
    expect([stale.tone, stale.label]).toEqual(["bad", "Stale · 12 days old"]);
    expect(stale.title).toContain("10-day threshold");
    expect(fundStatusBadge(fund({ freshness: { ...fund().freshness, age_days: 1 } })).label).toBe("Up to date · 1 day old");
  });
});

describe("FundNavs table", () => {
  it("shows the latest NAV with its provenance and status", async () => {
    mount();
    const row = await screen.findByTestId("fund-row-HNZI");
    expect(row.textContent).toContain("1.2600 on");
    expect(row.textContent).toContain("Harbour · unit-prices.pdf");
    expect(row.textContent).toContain("Up to date · 2 days old");
  });

  it("explains an empty master", async () => {
    m.funds.mockResolvedValue(response([]));
    mount();
    expect(await screen.findByText(/No managed funds in the investment master yet/)).toBeTruthy();
  });

  it("saves a per-fund threshold, filling the default days when the cadence changes", async () => {
    m.setFundPolicy.mockResolvedValue({ id: "f1" });
    const user = userEvent.setup();
    mount();
    await screen.findByTestId("fund-row-HNZI");
    const save = screen.getByRole("button", { name: "Save threshold for Harbour NZ Index Shares Fund" });
    expect(save.hasAttribute("disabled")).toBe(true);                                  // nothing changed yet
    await user.selectOptions(screen.getByLabelText("Expected cadence for Harbour NZ Index Shares Fund"), "monthly");
    expect((screen.getByLabelText("Stale after days for Harbour NZ Index Shares Fund") as HTMLInputElement).value).toBe("40");
    await user.clear(screen.getByLabelText("Stale after days for Harbour NZ Index Shares Fund"));
    await user.type(screen.getByLabelText("Stale after days for Harbour NZ Index Shares Fund"), "45");
    await user.click(save);
    await waitFor(() => expect(m.setFundPolicy).toHaveBeenCalledWith("f1", "monthly", 45));
  });

  it("blocks an invalid threshold", async () => {
    const user = userEvent.setup();
    mount();
    await screen.findByTestId("fund-row-HNZI");
    const days = screen.getByLabelText("Stale after days for Harbour NZ Index Shares Fund");
    for (const bad of ["0", "-3", "abc", "2.5", "999", ""]) {
      await user.clear(days);
      if (bad) await user.type(days, bad);
      expect(screen.getByRole("button", { name: /Save threshold/ }).hasAttribute("disabled"), bad).toBe(true);
    }
  });

  it("is read-only for people who cannot edit, and says so", async () => {
    m.funds.mockResolvedValue(response([fund()], false));
    mount();
    await screen.findByTestId("fund-row-HNZI");
    expect(screen.getByLabelText("Expected cadence for Harbour NZ Index Shares Fund").hasAttribute("disabled")).toBe(true);
    expect(screen.getByLabelText("Fund NAV file").hasAttribute("disabled")).toBe(true);
    expect(screen.getByText("Only an approval editor can import NAVs or change thresholds.")).toBeTruthy();
  });
});

describe("FundNavs import", () => {
  it("previews first with the typed provenance, shows rejected lines, then imports", async () => {
    m.importFundNavs.mockResolvedValueOnce(report()).mockResolvedValueOnce(report({ dry_run: false }));
    const user = userEvent.setup();
    mount();
    await screen.findByTestId("fund-row-HNZI");
    const importBtn = screen.getByRole("button", { name: "Import" });
    expect(importBtn.hasAttribute("disabled")).toBe(true);
    await user.type(screen.getByLabelText("Default source"), "Harbour");
    await user.type(screen.getByLabelText("Default source document"), "march.pdf");
    await user.upload(screen.getByLabelText("Fund NAV file"), csv());
    expect(importBtn.hasAttribute("disabled")).toBe(true);                             // not previewed yet
    await user.click(screen.getByRole("button", { name: "Preview" }));
    const box = await screen.findByRole("status", { name: "Fund NAV import result" });
    expect(box.textContent).toContain("Preview (nothing saved yet)");
    expect(box.textContent).toContain("2 new");
    expect(box.textContent).toContain("1 rejected");
    expect(within(box).getByText("unknown or ambiguous fund 'NOPE'")).toBeTruthy();
    expect(m.importFundNavs).toHaveBeenLastCalledWith(expect.any(File), { source: "Harbour", document: "march.pdf", dryRun: true });
    await user.click(screen.getByRole("button", { name: "Import" }));
    await waitFor(() => expect(m.importFundNavs).toHaveBeenLastCalledWith(expect.any(File), expect.objectContaining({ dryRun: false })));
    await waitFor(() => expect(m.funds.mock.calls.length).toBeGreaterThan(1));       // the table reloads after a real import
  });

  it("discards the preview when the provenance text changes", async () => {
    m.importFundNavs.mockResolvedValue(report());
    const user = userEvent.setup();
    mount();
    await screen.findByTestId("fund-row-HNZI");
    await user.upload(screen.getByLabelText("Fund NAV file"), csv());
    await user.click(screen.getByRole("button", { name: "Preview" }));
    await screen.findByRole("status", { name: "Fund NAV import result" });
    await user.type(screen.getByLabelText("Default source"), "X");
    expect(screen.queryByRole("status", { name: "Fund NAV import result" })).toBeNull();
  });

  it("cannot import a preview that would change nothing, and shows server errors", async () => {
    m.importFundNavs.mockResolvedValueOnce(report({ inserted: 0, rejected: [], unchanged: 3 })).mockRejectedValueOnce(new Error("file is larger than 2 MB"));
    const user = userEvent.setup();
    mount();
    await screen.findByTestId("fund-row-HNZI");
    await user.upload(screen.getByLabelText("Fund NAV file"), csv());
    await user.click(screen.getByRole("button", { name: "Preview" }));
    await screen.findByRole("status", { name: "Fund NAV import result" });
    expect(screen.getByRole("button", { name: "Import" }).hasAttribute("disabled")).toBe(true);
    await user.click(screen.getByRole("button", { name: "Preview" }));
    expect((await screen.findByRole("alert")).textContent).toContain("larger than 2 MB");
  });
});
