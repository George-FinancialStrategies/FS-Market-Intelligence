import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { MasterImportReport, ReviewItem, WatchlistImportReport } from "../../api/types";
import { WorkspaceProvider } from "../../state/workspace";
import { MasterImport } from "./MasterImport";
import { ReportTable } from "./ReportTable";
import { diffFields, ReviewQueue } from "./ReviewQueue";
import { WatchlistImport } from "./WatchlistImport";

vi.mock("../../api/client", () => ({
  api: { watchlists: vi.fn(), importWatchlist: vi.fn(), importMaster: vi.fn(), reviewQueue: vi.fn(), resolveReview: vi.fn() },
  ApiError: class extends Error {},
}));
import { api } from "../../api/client";
const m = vi.mocked(api);

const wlReport = (over: Partial<WatchlistImportReport> = {}): WatchlistImportReport => ({
  dry_run: true, format: "table", mode: "append", total: 3, added: 2, duplicates: 0, unmatched: 1, ambiguous: 0, rejected: 0,
  lists: [{ name: "Imported list", id: null, created: true, added: 2 }],
  rows: [
    { line: 2, input: "FPH", status: "added", reason: "", investment_id: "a", ticker: "FPH", name: "Fisher & Paykel", section: null },
    { line: 3, input: "CBA", status: "added", reason: "", investment_id: "b", ticker: "CBA", name: "Commonwealth Bank", section: null },
    { line: 4, input: "ZZZ", status: "unmatched", reason: "ticker ZZZ is not in the investment master", investment_id: null, ticker: "", name: "", section: null },
  ], ...over,
});

const masterReport = (over: Partial<MasterImportReport> = {}): MasterImportReport => ({
  dry_run: true, total: 3, created: 1, matched: 1, updated: 0, queued: 1, errors: 0, can_approve: true,
  rows: [
    { line: 2, status: "created", name: "Fisher & Paykel", ticker: "FPH", message: "new investment", investment_id: "a", review_id: null },
    { line: 3, status: "matched", name: "Commonwealth Bank", ticker: "CBA", message: "already in the master, unchanged", investment_id: "b", review_id: null },
    { line: 4, status: "queued", name: "Fisher and Paykel Ltd", ticker: "FPHX", message: "sent to the review queue, not merged", investment_id: "a", review_id: 7 },
  ], ...over,
});

const csv = (name = "x.csv") => new File(["ticker\nFPH\n"], name, { type: "text/csv" });

beforeEach(() => {
  localStorage.clear();
  vi.clearAllMocks();
  m.watchlists.mockResolvedValue([
    { id: 1, name: "FS approved", kind: "approved_group", item_count: 3 },
    { id: 2, name: "My watchlist", kind: "personal", item_count: 1 },
  ]);
  m.reviewQueue.mockResolvedValue({ can_resolve: true, items: [] });
});
afterEach(cleanup);

describe("diffFields", () => {
  const base = { fs_name: "Fisher", type: "SHARE", currency: "NZD", venue_mic: "XNZE", ticker: "FPH", isin: "NZFAPE0001S2" };
  it("is empty for an identical key and for no candidate", () => {
    expect(diffFields(base, { ...base }).size).toBe(0);
    expect(diffFields(base, null).size).toBe(0);
  });
  it("highlights the identifying fields that differ, case-insensitively", () => {
    const d = diffFields({ ...base, currency: "AUD", venue_mic: "xasx", ticker: "fph" }, base);
    expect([...d].sort()).toEqual(["currency", "venue_mic"]);
  });
  it("flags an ISIN that one side has and the other lacks", () => {
    expect(diffFields({ ...base, isin: null }, base).has("isin")).toBe(true);
    expect(diffFields({ ...base, isin: null }, { ...base, isin: null }).has("isin")).toBe(false);
  });
});

describe("ReportTable", () => {
  const rows = (n: number, status = "added") => Array.from({ length: n }, (_, i) => ({ key: i, line: i + 2, status, title: `row ${i}`, detail: "" }));
  it("labels every row with a plain-language result", () => {
    render(<ReportTable label="r" rows={[...rows(1, "added"), ...rows(1, "queued"), ...rows(1, "error")].map((r, i) => ({ ...r, key: i }))} />);
    expect(screen.getByText("Added")).toBeTruthy();
    expect(screen.getByText("Needs review")).toBeTruthy();
    expect(screen.getByText("Error")).toBeTruthy();
  });
  it("lets problems be isolated, and does so automatically for long reports", async () => {
    const user = userEvent.setup();
    const long = [...rows(20), { key: 99, line: 99, status: "unmatched", title: "ZZZ", detail: "not found" }];
    render(<ReportTable label="r" rows={long} />);
    expect(screen.getAllByRole("row")).toHaveLength(2);                           // header + the single problem row
    await user.click(screen.getByLabelText(/Show only the 1 row/));
    expect(screen.getAllByRole("row")).toHaveLength(22);
  });
  it("shows everything for a short report", () => {
    render(<ReportTable label="r" rows={[...rows(3), { key: 9, line: 9, status: "error", title: "bad", detail: "x" }]} />);
    expect(screen.getAllByRole("row")).toHaveLength(5);
  });
});

describe("WatchlistImport", () => {
  const mount = () => render(<WorkspaceProvider><WatchlistImport /></WorkspaceProvider>);

  it("links to the export of the open list", async () => {
    mount();
    const link = await screen.findByTestId("export-watchlist");
    expect(link.getAttribute("href")).toBe("/api/watchlists/1/export.csv");
    expect(link.textContent).toContain("FS approved");
  });

  it("requires a preview before importing, and imports exactly what was previewed", async () => {
    m.importWatchlist.mockResolvedValueOnce(wlReport()).mockResolvedValueOnce(wlReport({ dry_run: false }));
    const user = userEvent.setup();
    mount();
    await screen.findByTestId("export-watchlist");
    const importBtn = screen.getByRole("button", { name: "Import" });
    expect(importBtn.hasAttribute("disabled")).toBe(true);                        // nothing chosen yet
    await user.upload(screen.getByLabelText("Watchlist file"), csv());
    expect(importBtn.hasAttribute("disabled")).toBe(true);                        // chosen, but not previewed
    await user.click(screen.getByRole("button", { name: "Preview" }));
    const status = await screen.findByRole("status", { name: "Watchlist import result" });
    expect(status.textContent).toContain("Preview (nothing saved yet)");
    expect(status.textContent).toContain("2 to add");
    expect(status.textContent).toContain("1 not found");
    expect(within(status).getByText("ticker ZZZ is not in the investment master")).toBeTruthy();
    expect(m.importWatchlist).toHaveBeenLastCalledWith(expect.any(File), { watchlistId: null, newName: "Imported list", mode: "append", dryRun: true, splitSections: false });
    await user.click(screen.getByRole("button", { name: "Import" }));
    await waitFor(() => expect(m.importWatchlist).toHaveBeenCalledTimes(2));
    expect(m.importWatchlist).toHaveBeenLastCalledWith(expect.any(File), expect.objectContaining({ dryRun: false, newName: "Imported list" }));
    expect((await screen.findByRole("status", { name: "Watchlist import result" })).textContent).toContain("Imported");
  });

  it("forgets the preview when anything changes, so Import never runs something unseen", async () => {
    m.importWatchlist.mockResolvedValue(wlReport());
    const user = userEvent.setup();
    mount();
    await screen.findByTestId("export-watchlist");
    await user.upload(screen.getByLabelText("Watchlist file"), csv());
    await user.click(screen.getByRole("button", { name: "Preview" }));
    await screen.findByRole("status", { name: "Watchlist import result" });
    await user.clear(screen.getByLabelText("New list name"));
    await user.type(screen.getByLabelText("New list name"), "Other");
    expect(screen.queryByRole("status", { name: "Watchlist import result" })).toBeNull();
    expect(screen.getByRole("button", { name: "Import" }).hasAttribute("disabled")).toBe(true);
  });

  it("cannot import when the preview would add nothing", async () => {
    m.importWatchlist.mockResolvedValue(wlReport({ added: 0, unmatched: 3 }));
    const user = userEvent.setup();
    mount();
    await screen.findByTestId("export-watchlist");
    await user.upload(screen.getByLabelText("Watchlist file"), csv());
    await user.click(screen.getByRole("button", { name: "Preview" }));
    await screen.findByRole("status", { name: "Watchlist import result" });
    expect(screen.getByRole("button", { name: "Import" }).hasAttribute("disabled")).toBe(true);
  });

  it("targets the open list with append or replace, and warns about replace", async () => {
    m.importWatchlist.mockResolvedValue(wlReport());
    const user = userEvent.setup();
    mount();
    await screen.findByTestId("export-watchlist");
    await user.click(screen.getByLabelText(/The open list/));
    expect(screen.queryByText(/Replace removes/)).toBeNull();
    await user.selectOptions(screen.getByLabelText("Import mode"), "replace");
    expect(screen.getByText(/Replace removes the list/)).toBeTruthy();
    await user.upload(screen.getByLabelText("Watchlist file"), csv());
    await user.click(screen.getByRole("button", { name: "Preview" }));
    await waitFor(() => expect(m.importWatchlist).toHaveBeenCalledWith(expect.any(File),
      { watchlistId: 1, newName: undefined, mode: "replace", dryRun: true, splitSections: false }));
  });

  it("offers per-section lists only for TradingView .txt files", async () => {
    const user = userEvent.setup();
    mount();
    await screen.findByTestId("export-watchlist");
    await user.upload(screen.getByLabelText("Watchlist file"), csv("a.csv"));
    expect(screen.queryByLabelText(/one list per TradingView section/)).toBeNull();
    await user.upload(screen.getByLabelText("Watchlist file"), csv("tv.txt"));
    expect(screen.getByLabelText(/one list per TradingView section/)).toBeTruthy();
  });

  it("shows a server rejection plainly", async () => {
    m.importWatchlist.mockRejectedValue(new Error("the file needs a ticker (or symbol) column, or an isin column"));
    const user = userEvent.setup();
    mount();
    await screen.findByTestId("export-watchlist");
    await user.upload(screen.getByLabelText("Watchlist file"), csv());
    await user.click(screen.getByRole("button", { name: "Preview" }));
    expect((await screen.findByRole("alert")).textContent).toContain("needs a ticker");
  });
});

describe("MasterImport", () => {
  const mount = (onChanged = vi.fn()) => { render(<WorkspaceProvider><MasterImport onChanged={onChanged} /></WorkspaceProvider>); return onChanged; };

  it("offers both exports", () => {
    mount();
    expect(screen.getByTestId("export-master-all").getAttribute("href")).toBe("/api/investments/export.csv?status=all");
    expect(screen.getByTestId("export-master-approved").getAttribute("href")).toBe("/api/investments/export.csv?status=approved");
  });

  it("previews, then imports, then tells the review queue to reload", async () => {
    m.importMaster.mockResolvedValueOnce(masterReport()).mockResolvedValueOnce(masterReport({ dry_run: false }));
    const user = userEvent.setup();
    const onChanged = mount();
    await user.upload(screen.getByLabelText("Investment master file"), csv());
    await user.click(screen.getByRole("button", { name: "Preview" }));
    const box = await screen.findByRole("status", { name: "Investment import result" });
    expect(box.textContent).toContain("1 new");
    expect(box.textContent).toContain("1 for review");
    expect(box.textContent).toContain("1 unchanged");
    expect(onChanged).not.toHaveBeenCalled();                                     // a preview changes nothing
    await user.click(screen.getByRole("button", { name: "Import" }));
    await waitFor(() => expect(m.importMaster).toHaveBeenLastCalledWith(expect.any(File), false));
    await waitFor(() => expect(onChanged).toHaveBeenCalled());
  });

  it("explains that a non-editor cannot approve, and counts errors", async () => {
    m.importMaster.mockResolvedValue(masterReport({ can_approve: false, errors: 2, created: 0, queued: 0, matched: 1,
      rows: [{ line: 2, status: "error", name: "X", ticker: "", message: "type must be one of SHARE, ETF", investment_id: null, review_id: null }] }));
    const user = userEvent.setup();
    mount();
    await user.upload(screen.getByLabelText("Investment master file"), csv());
    await user.click(screen.getByRole("button", { name: "Preview" }));
    const box = await screen.findByRole("status", { name: "Investment import result" });
    expect(box.textContent).toContain("2 errors");
    expect(box.textContent).toContain("not an approval editor");
    expect(within(box).getByText("type must be one of SHARE, ETF")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Import" }).hasAttribute("disabled")).toBe(true);   // no changes to make
  });

  it("shows upload errors such as an oversize file", async () => {
    m.importMaster.mockRejectedValue(new Error("file is larger than 2 MB"));
    const user = userEvent.setup();
    mount();
    await user.upload(screen.getByLabelText("Investment master file"), csv());
    await user.click(screen.getByRole("button", { name: "Preview" }));
    expect((await screen.findByRole("alert")).textContent).toContain("larger than 2 MB");
  });
});

describe("ReviewQueue", () => {
  const item = (over: Partial<ReviewItem> = {}): ReviewItem => ({
    id: 7, source_file: "m.csv", row_number: 4, match_score: 0.86, reason: "fuzzy",
    row: { fs_name: "Fisher and Paykel Healthcare Ltd", type: "SHARE", currency: "AUD", ticker: "FPHX", venue_mic: "XASX", isin: null, share_class: null },
    candidate: { id: "c1", fs_name: "Fisher & Paykel Healthcare", type: "SHARE", currency: "NZD", venue_mic: "XNZE", ticker: "FPH", isin: "NZFAPE0001S2", approved_status: "approved" },
    status: "open", ...over,
  });
  const mount = () => render(<WorkspaceProvider><ReviewQueue version={0} onChanged={() => undefined} /></WorkspaceProvider>);

  it("shows the incoming row beside the closest existing one with the score and the differences", async () => {
    m.reviewQueue.mockResolvedValue({ can_resolve: true, items: [item()] });
    mount();
    const li = await screen.findByTestId("review-item");
    expect(li.textContent).toContain("86% similar name");
    expect(li.textContent).toContain("Fisher and Paykel Healthcare Ltd");
    expect(li.textContent).toContain("Fisher & Paykel Healthcare");
    expect(li.textContent).toMatch(/Differs in: .*currency/);
    expect(li.querySelectorAll(".diff").length).toBeGreaterThanOrEqual(4);       // ticker, venue, currency, isin on both sides
    expect(screen.getByText(/1 waiting/)).toBeTruthy();
  });

  it.each([["Same investment", "merge"], ["Different investment", "create"], ["Reject row", "reject"]])(
    "%s resolves the item as %s", async (label, decision) => {
      m.reviewQueue.mockResolvedValue({ can_resolve: true, items: [item()] });
      m.resolveReview.mockResolvedValue({ id: 7, decision, investment_id: null });
      const user = userEvent.setup();
      mount();
      await user.click(await screen.findByRole("button", { name: label }));
      await waitFor(() => expect(m.resolveReview).toHaveBeenCalledWith(7, decision));
    });

  it("disables every decision for users who may not resolve, and says so", async () => {
    m.reviewQueue.mockResolvedValue({ can_resolve: false, items: [item()] });
    mount();
    await screen.findByTestId("review-item");
    for (const n of ["Same investment", "Different investment", "Reject row"]) {
      expect(screen.getByRole("button", { name: n }).hasAttribute("disabled")).toBe(true);
    }
    expect(screen.getByText("Only an approval editor can resolve these.")).toBeTruthy();
  });

  it("cannot merge when the candidate no longer exists", async () => {
    m.reviewQueue.mockResolvedValue({ can_resolve: true, items: [item({ candidate: null })] });
    mount();
    await screen.findByTestId("review-item");
    expect(screen.getByRole("button", { name: "Same investment" }).hasAttribute("disabled")).toBe(true);
    expect(screen.getByText("(no longer exists)")).toBeTruthy();
  });

  it("shows an empty state", async () => {
    mount();
    expect(await screen.findByText("Nothing waiting for review.")).toBeTruthy();
  });
});
