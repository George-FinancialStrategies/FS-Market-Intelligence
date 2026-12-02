import { describe, expect, it } from "vitest";
import type { SavedLayout } from "../api/types";
import { INITIAL, applyLayout, reducer, restore, selectedId, toLayoutInput, type Workspace, type WorkspaceAction } from "./model";

const run = (s: Workspace, ...actions: WorkspaceAction[]) => actions.reduce(reducer, s);
const ids = (s: Workspace) => s.panels.map((p) => p.investmentId);
const tfs = (s: Workspace) => s.panels.map((p) => p.timeframe);

describe("linked symbol", () => {
  it("selecting changes every panel when linked", () => {
    const s = run(INITIAL, { type: "layout", count: 4 }, { type: "select", id: "FPH" });
    expect(ids(s)).toEqual(["FPH", "FPH", "FPH", "FPH"]);
  });
  it("selecting changes only the active panel when unlinked", () => {
    const s = run(INITIAL, { type: "layout", count: 2 }, { type: "select", id: "FPH" }, { type: "link", key: "symbol", value: false },
      { type: "active", index: 1 }, { type: "select", id: "AIA" });
    expect(ids(s).slice(0, 2)).toEqual(["FPH", "AIA"]);
    expect(selectedId(s)).toBe("AIA");
  });
  it("re-linking snaps every panel to the active panel's symbol", () => {
    const s = run(INITIAL, { type: "link", key: "symbol", value: false }, { type: "layout", count: 2 }, { type: "select", id: "A" },
      { type: "active", index: 1 }, { type: "select", id: "B" }, { type: "link", key: "symbol", value: true });
    expect(ids(s).slice(0, 2)).toEqual(["B", "B"]);
  });
  it("is a no-op (same identity) when nothing changes", () => {
    const s = run(INITIAL, { type: "select", id: "X" });
    expect(reducer(s, { type: "select", id: "X" })).toBe(s);
  });
});

describe("linked timeframe", () => {
  it("is independent by default so multi-timeframe layouts work", () => {
    const s = run(INITIAL, { type: "layout", count: 4 });
    expect(tfs(s)).toEqual(["1d", "1w", "1mo", "1d"]);
    const t = run(s, { type: "timeframe", value: "1w", panel: 0 });
    expect(tfs(t).slice(0, 3)).toEqual(["1w", "1w", "1mo"]);
  });
  it("changes all panels when linked, and re-linking snaps to the active panel", () => {
    const s = run(INITIAL, { type: "layout", count: 2 }, { type: "link", key: "timeframe", value: true }, { type: "timeframe", value: "1mo" });
    expect(tfs(s)).toEqual(["1mo", "1mo", "1mo", "1mo"]);
    const u = run(INITIAL, { type: "layout", count: 2 }, { type: "timeframe", value: "1w", panel: 1 }, { type: "active", index: 1 },
      { type: "link", key: "timeframe", value: true });
    expect(tfs(u).slice(0, 2)).toEqual(["1w", "1w"]);
  });
});

describe("layout switching", () => {
  it("new panels start on the current symbol with sensible timeframes", () => {
    const s = run(INITIAL, { type: "select", id: "FPH" }, { type: "layout", count: 4 });
    expect(s.layoutCount).toBe(4);
    expect(ids(s)).toEqual(["FPH", "FPH", "FPH", "FPH"]);
    expect(tfs(s)).toEqual(["1d", "1w", "1mo", "1d"]);
  });
  it("shrinking keeps hidden panel state and clamps the active panel", () => {
    const s = run(INITIAL, { type: "layout", count: 4 }, { type: "active", index: 3 }, { type: "timeframe", value: "1w", panel: 3 },
      { type: "layout", count: 1 });
    expect(s.active).toBe(0);
    expect(s.panels[3].timeframe).toBe("1w");          // preserved for when the user grows the layout again
  });
  it("ignores an out-of-range active panel", () => {
    expect(run(INITIAL, { type: "active", index: 3 }).active).toBe(0);
  });
  it("indicators are per panel and never linked", () => {
    const s = run(INITIAL, { type: "layout", count: 2 }, { type: "toggleIndicator", id: "macd", panel: 1 });
    expect(s.panels[1].indicators).toContain("macd");
    expect(s.panels[0].indicators).not.toContain("macd");
  });
});

const saved: SavedLayout = {
  id: 7, name: "Daily + weekly", panel_count: 2, link_symbol: true, link_timeframe: false, link_crosshair: false, updated_at: "x",
  panels: [
    { slot: 0, investment_id: "FPH", timeframe: "1d", indicators: ["sma50", "rsi", "bogus"], options: { range: "5Y" } },
    { slot: 1, investment_id: null, timeframe: "1w", indicators: ["macd"], options: { range: "5Y" } },
  ],
};

describe("saved layouts", () => {
  it("applies a saved layout, dropping unknown indicators and keeping the reference", () => {
    const s = applyLayout(INITIAL, saved);
    expect(s.layoutCount).toBe(2);
    expect(s.panels[0].indicators).toEqual(["sma50", "rsi"]);
    expect(s.panels[1]).toMatchObject({ investmentId: null, timeframe: "1w" });
    expect(s.links).toEqual({ symbol: true, timeframe: false, crosshair: false });
    expect(s.range).toBe("5Y");
    expect([s.layoutId, s.layoutName, s.active]).toEqual([7, "Daily + weekly", 0]);
    expect(s.panels).toHaveLength(4);                  // missing slots get defaults
  });
  it("round-trips through the save payload", () => {
    const s = applyLayout(INITIAL, saved);
    const input = toLayoutInput(s, "Copy");
    expect(input).toMatchObject({ name: "Copy", panel_count: 2, link_crosshair: false });
    expect(input.panels).toHaveLength(2);
    expect(input.panels[0]).toEqual({ slot: 0, investment_id: "FPH", timeframe: "1d", indicators: ["sma50", "rsi"], options: { range: "5Y" } });
    const again = applyLayout(INITIAL, { ...input, id: 9, updated_at: "y" });
    expect(again.panels.slice(0, 2)).toEqual(s.panels.slice(0, 2));
  });
});

describe("restore", () => {
  it("falls back to defaults on bad storage", () => {
    expect(restore(null)).toEqual(INITIAL);
    expect(restore("not json")).toEqual(INITIAL);
  });
  it("sanitises every field", () => {
    const r = restore(JSON.stringify({
      layoutCount: 3, active: 9, range: "nope", watchlistId: "x", links: { symbol: "yes", crosshair: false },
      panels: [{ investmentId: 5, timeframe: "weird", indicators: ["rsi", "bogus"] }, { investmentId: "A", timeframe: "1mo", indicators: [] }],
    }));
    expect(r.layoutCount).toBe(1);
    expect(r.active).toBe(0);
    expect(r.range).toBe(INITIAL.range);
    expect(r.watchlistId).toBeNull();
    expect(r.links).toEqual({ symbol: true, timeframe: false, crosshair: false });
    expect(r.panels[0]).toEqual({ investmentId: null, timeframe: "1d", indicators: ["rsi"] });
    expect(r.panels[1]).toEqual({ investmentId: "A", timeframe: "1mo", indicators: [] });
    expect(r.panels).toHaveLength(4);
  });
  it("restores a valid 4-up workspace", () => {
    const s = run(INITIAL, { type: "layout", count: 4 }, { type: "select", id: "FPH" }, { type: "active", index: 2 });
    expect(restore(JSON.stringify(s))).toEqual(s);
  });
});
