import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { SearchHit, Watchlist, WatchlistMeta } from "../api/types";
import { WatchlistPanel, freshnessDot } from "../features/watchlists/WatchlistPanel";
import { INITIAL, reducer, restore, useUi, useWorkspace, WorkspaceProvider } from "../state/workspace";
import { CommandPalette } from "./CommandPalette";

vi.mock("../api/client", () => ({
  api: {
    search: vi.fn(),
    watchlists: vi.fn(),
    watchlist: vi.fn(),
    createWatchlist: vi.fn(),
    removeItem: vi.fn(),
    refreshWatchlist: vi.fn(),
    renameWatchlist: vi.fn(),
    deleteWatchlist: vi.fn(),
  },
  ApiError: class extends Error {},
}));
import { api } from "../api/client";
const mocked = vi.mocked(api);

const hit = (ticker: string, name: string, over: Partial<SearchHit> = {}): SearchHit => ({
  id: `id-${ticker}`, ticker, name, type: "SHARE", venue_mic: "XNZE", currency: "NZD", approved_status: "approved", ...over,
});

function Harness({ onSelect }: { onSelect: (h: SearchHit) => void }) {
  const ui = useUi();
  return (
    <>
      <button onClick={() => ui.setPaletteOpen(true)}>open</button>
      <CommandPalette onSelect={onSelect} />
    </>
  );
}

beforeEach(() => { localStorage.clear(); vi.clearAllMocks(); });
afterEach(cleanup);

describe("CommandPalette", () => {
  it("searches as you type, navigates with the keyboard and selects on Enter", async () => {
    mocked.search.mockResolvedValue([hit("FPH", "Fisher & Paykel Healthcare"), hit("FPA", "Another Fund", { type: "ETF" })]);
    const onSelect = vi.fn();
    const user = userEvent.setup();
    render(<WorkspaceProvider><Harness onSelect={onSelect} /></WorkspaceProvider>);
    await user.click(screen.getByText("open"));
    const box = await screen.findByRole("combobox");
    await user.type(box, "fp");
    await screen.findByText("Fisher & Paykel Healthcare");
    expect(mocked.search).toHaveBeenLastCalledWith("fp", expect.anything());
    await user.keyboard("{ArrowDown}{Enter}");
    expect(onSelect).toHaveBeenCalledWith(expect.objectContaining({ ticker: "FPA" }));
    expect(screen.queryByRole("dialog")).toBeNull();                  // closes after choosing
  });

  it("closes on Escape and remembers recent choices", async () => {
    mocked.search.mockResolvedValue([hit("CBA", "Commonwealth Bank", { venue_mic: "XASX", currency: "AUD" })]);
    const user = userEvent.setup();
    render(<WorkspaceProvider><Harness onSelect={() => undefined} /></WorkspaceProvider>);
    await user.click(screen.getByText("open"));
    await user.type(await screen.findByRole("combobox"), "cba");
    await user.click(await screen.findByText("Commonwealth Bank"));
    await user.click(screen.getByText("open"));
    expect(await screen.findByText("Recent")).toBeTruthy();
    expect(screen.getByText("Commonwealth Bank")).toBeTruthy();
    await user.keyboard("{Escape}");
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("shows an empty state, pending status and API errors without crashing", async () => {
    const user = userEvent.setup();
    render(<WorkspaceProvider><Harness onSelect={() => undefined} /></WorkspaceProvider>);
    mocked.search.mockResolvedValueOnce([]);
    await user.click(screen.getByText("open"));
    await user.type(await screen.findByRole("combobox"), "zzz");
    expect(screen.queryByText(/No matches/)).toBeNull();           // not before the search has answered
    expect(await screen.findByText(/No matches/)).toBeTruthy();
    expect(mocked.search).toHaveBeenCalledWith("zzz", expect.anything());
    mocked.search.mockResolvedValueOnce([hit("MEL", "Meridian", { approved_status: "pending" })]);
    await user.clear(screen.getByRole("combobox"));
    await user.type(screen.getByRole("combobox"), "mel");
    expect(await screen.findByText("pending")).toBeTruthy();
    mocked.search.mockRejectedValueOnce(new Error("boom"));
    await user.clear(screen.getByRole("combobox"));
    await user.type(screen.getByRole("combobox"), "x");
    expect(await screen.findByText("boom")).toBeTruthy();
  });
});

const metas: WatchlistMeta[] = [
  { id: 1, name: "FS approved", kind: "approved_group", item_count: 2 },
  { id: 2, name: "My watchlist", kind: "personal", item_count: 0 },
];
const approved: Watchlist = {
  id: 1, name: "FS approved", kind: "approved_group",
  items: [
    { investment_id: "a", ticker: "FPH", name: "Fisher & Paykel", type: "SHARE", currency: "NZD", venue_mic: "XNZE", approved_status: "approved",
      last_close: 30.5, change_pct: 0.0123, last_date: "2026-11-27", licence_class: "fixture", freshness: { status: "fresh", is_stale: false, lag_sessions: 0, reason: null } },
    { investment_id: "b", ticker: "CBA", name: "Commonwealth Bank", type: "SHARE", currency: "AUD", venue_mic: "XASX", approved_status: "approved",
      last_close: null, change_pct: null, last_date: null, licence_class: null, freshness: { status: "no_data", is_stale: true, lag_sessions: 0, reason: "no bars stored" } },
  ],
};

function Probe() {
  const { state } = useWorkspace();
  return <output data-testid="sel">{state.selectedId ?? "none"}</output>;
}

describe("WatchlistPanel", () => {
  beforeEach(() => {
    mocked.watchlists.mockResolvedValue(metas);
    mocked.watchlist.mockResolvedValue(approved);
  });

  it("lists approved groups first, shows prices, change and freshness dots", async () => {
    render(<WorkspaceProvider><WatchlistPanel /></WorkspaceProvider>);
    expect(await screen.findByText("FPH")).toBeTruthy();
    expect(screen.getByText("30.50")).toBeTruthy();
    expect(screen.getByText("+1.23%").className).toContain("up");
    const groups = screen.getByRole("group", { name: "Approved groups" });
    expect(groups.textContent).toContain("FS approved");
    expect(screen.getByText("Approved group · shared")).toBeTruthy();
    expect(screen.queryByText("Rename")).toBeNull();                   // shared groups are not renameable here
    const row = screen.getByTestId("wl-row-CBA");
    expect(row.querySelector(".dot.bad")).toBeTruthy();                // no data is never shown as fresh
    expect(screen.getAllByText("–").length).toBeGreaterThan(0);
  });

  it("selects an instrument on click and removes with the × button", async () => {
    mocked.removeItem.mockResolvedValue(undefined);
    const user = userEvent.setup();
    render(<WorkspaceProvider><WatchlistPanel /><Probe /></WorkspaceProvider>);
    await user.click(await screen.findByTestId("wl-row-FPH"));
    expect(screen.getByTestId("sel").textContent).toBe("a");
    await user.click(screen.getByLabelText("Remove CBA"));
    await waitFor(() => expect(mocked.removeItem).toHaveBeenCalledWith(1, "b"));
    expect(screen.getByTestId("sel").textContent).toBe("a");          // removing another row keeps the selection
  });

  it("creates a new watchlist from the inline form", async () => {
    mocked.createWatchlist.mockResolvedValue({ id: 9 });
    const user = userEvent.setup();
    render(<WorkspaceProvider><WatchlistPanel /></WorkspaceProvider>);
    await user.click(await screen.findByLabelText("New watchlist"));
    await user.type(screen.getByPlaceholderText("New list name"), "NZ core{Enter}");
    await waitFor(() => expect(mocked.createWatchlist).toHaveBeenCalledWith("NZ core"));
  });

  it("explains empty lists and surfaces server errors", async () => {
    mocked.watchlists.mockResolvedValue([metas[1]]);
    mocked.watchlist.mockResolvedValue({ id: 2, name: "My watchlist", kind: "personal", items: [] });
    render(<WorkspaceProvider><WatchlistPanel /></WorkspaceProvider>);
    expect(await screen.findByText(/Empty\./)).toBeTruthy();
    cleanup();
    mocked.watchlist.mockRejectedValue(new Error("watchlist 2 not found"));
    render(<WorkspaceProvider><WatchlistPanel /></WorkspaceProvider>);
    expect(await screen.findByText("watchlist 2 not found")).toBeTruthy();
  });

  it("freshnessDot distinguishes fresh, stale, missing and funds", () => {
    const base = approved.items[0];
    expect(freshnessDot(base).cls).toBe("dot ok");
    expect(freshnessDot({ ...base, freshness: { status: "stale", is_stale: true, lag_sessions: 2, reason: "2 behind" } }).cls).toBe("dot bad");
    expect(freshnessDot({ ...base, freshness: null }).cls).toBe("dot bad");
    expect(freshnessDot({ ...base, type: "FUND", freshness: null }).cls).toBe("dot info");
  });
});

describe("workspace state", () => {
  it("reduces actions immutably", () => {
    const a = reducer(INITIAL, { type: "select", id: "x" });
    expect(a.selectedId).toBe("x");
    expect(INITIAL.selectedId).toBeNull();
    expect(reducer(a, { type: "timeframe", value: "1w" }).timeframe).toBe("1w");
    expect(reducer(a, { type: "toggleIndicator", id: "rsi" }).indicators).not.toContain("rsi");
    expect(reducer(a, { type: "select", id: "x" })).toBe(a);           // no-op keeps identity
  });

  it("restores saved state defensively", () => {
    expect(restore(null)).toEqual(INITIAL);
    expect(restore("not json")).toEqual(INITIAL);
    const r = restore(JSON.stringify({ selectedId: 5, timeframe: "weird", range: "nope", indicators: ["rsi", "bogus"], watchlistId: "x" }));
    expect(r).toEqual({ ...INITIAL, indicators: ["rsi"] });
    expect(restore(JSON.stringify({ selectedId: "abc", timeframe: "1mo", range: "5Y", watchlistId: 3 })))
      .toMatchObject({ selectedId: "abc", timeframe: "1mo", range: "5Y", watchlistId: 3 });
  });
});
