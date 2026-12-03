import { describe, expect, it } from "vitest";
import { flagBadge, rowBadges } from "../../lib/compareBadges";
import { sparkSegments } from "../../lib/spark";
import { MAX_COMPARE, INITIAL, reducer, restore, type Workspace, type WorkspaceAction } from "../../state/model";
import { breakCount, buildOption, colourFor, lastValues, seriesPoints, startValues, COMPARE_COLOURS } from "./comparePlan";
import { sortRows } from "./CompareTable";
import { meta, response, row } from "./testData";

const run = (s: Workspace, ...a: WorkspaceAction[]) => a.reduce(reducer, s);

describe("compare state", () => {
  it("seeds an empty comparison from the symbols already on screen, once", () => {
    const s = run(INITIAL, { type: "layout", count: 2 }, { type: "select", id: "FPH" }, { type: "view", value: "compare" });
    expect(s.view).toBe("compare");
    expect(s.compare.ids).toEqual(["FPH"]);                       // de-duplicated across panels
    const back = run(s, { type: "view", value: "charts" }, { type: "compareAdd", ids: ["AIA"] }, { type: "view", value: "compare" });
    expect(back.compare.ids).toEqual(["FPH", "AIA"]);             // an existing comparison is never overwritten
  });
  it("toggles the view and is a no-op when already there", () => {
    const s = run(INITIAL, { type: "view", value: "toggle" });
    expect(s.view).toBe("compare");
    expect(reducer(s, { type: "view", value: "compare" })).toBe(s);
    expect(run(s, { type: "view", value: "toggle" }).view).toBe("charts");
  });
  it("adds without duplicates, caps at the server limit and removes", () => {
    const many = Array.from({ length: 20 }, (_, i) => `id${i}`);
    const s = run(INITIAL, { type: "compareAdd", ids: ["a", "b", "a"] });
    expect(s.compare.ids).toEqual(["a", "b"]);
    expect(reducer(s, { type: "compareAdd", ids: ["a"] })).toBe(s);
    expect(run(s, { type: "compareAdd", ids: many }).compare.ids).toHaveLength(MAX_COMPARE);
    expect(run(s, { type: "compareRemove", id: "a" }).compare.ids).toEqual(["b"]);
    expect(run(s, { type: "compareClear" }).compare.ids).toEqual([]);
  });
  it("sets basis and currency independently", () => {
    const s = run(INITIAL, { type: "compareSet", currency: "NZD" }, { type: "compareSet", basis: "price" });
    expect(s.compare).toMatchObject({ basis: "price", currency: "NZD" });
  });
  it("round-trips through storage and sanitises junk", () => {
    const s = run(INITIAL, { type: "compareAdd", ids: ["a", "b"] }, { type: "compareSet", currency: "NZD" }, { type: "view", value: "compare" });
    expect(restore(JSON.stringify(s))).toEqual(s);
    const r = restore(JSON.stringify({ view: "weird", compare: { ids: ["x", 5, "x"], basis: "?", currency: "?" } }));
    expect(r.view).toBe("charts");
    expect(r.compare).toEqual({ ids: ["x"], basis: "total", currency: "local" });
  });
});

describe("row badges (data quality on every table row)", () => {
  it("shows freshness, licence and last-updated for a normal row", () => {
    const ids = rowBadges(row({ flags: [] }), meta()).map((b) => b.id);
    expect(ids).toEqual(["freshness", "licence", "updated"]);
  });
  it("marks a stale listed series red and a stale fund by its last NAV date", () => {
    const stale = { status: "stale" as const, is_stale: true, last_bar_date: "2026-11-20", lag_sessions: 5, reason: "5 behind" };
    expect(rowBadges(row(), meta({ freshness: stale }))[0]).toMatchObject({ tone: "bad", label: "Stale · 5 sessions behind" });
    const fund = rowBadges(row({ type: "FUND" }), meta({ type: "FUND", freshness: { ...stale, lag_sessions: null, reason: "40 days old" } }))[0];
    expect(fund.tone).toBe("bad");
    expect(fund.label).toContain("last NAV");
  });
  it("never shows a series without data as fresh", () => {
    expect(rowBadges(row(), undefined)[0].tone).toBe("bad");
    expect(rowBadges(row(), meta({ freshness: null }))[0].tone).toBe("bad");
  });
  it("translates every server flag into a badge, hiding only the redundant stale flag", () => {
    expect(flagBadge("gaps:3")).toMatchObject({ label: "3 gaps", tone: "warn" });
    expect(flagBadge("gaps:1")!.label).toBe("1 gap");
    expect(flagBadge("fx_missing:2")).toMatchObject({ tone: "warn" });
    expect(flagBadge("adjusted_close_mismatch")!.tone).toBe("bad");
    expect(flagBadge("split_already_applied:2024-06-10")!.title).toContain("2024-06-10");
    expect(flagBadge("fund_nav")!.label).toBe("Fund NAV");
    expect(flagBadge("period_under_1y")!.tone).toBe("neutral");
    expect(flagBadge("returns_excluded_for_missing_sessions")!.tone).toBe("warn");
    expect(flagBadge("stale")).toBeNull();
    expect(flagBadge("something_new")!.label).toBe("something_new");
  });
  it("tells the user a return was converted to NZD and via which pair", () => {
    const b = rowBadges(row({ flags: [] }), meta({ fx: "NZD/AUD" })).find((x) => x.id === "fx")!;
    expect(b.label).toBe("Converted via NZD/AUD");
    expect(b.title).toContain("Same-day rates only");
  });
  it("names the source document for manually imported NAVs", () => {
    const u = rowBadges(row({ type: "FUND", flags: [] }), response().meta[1]).find((x) => x.id === "updated")!;
    expect(u.title).toContain("Harbour (units.csv)");
  });
});

describe("comparison chart option", () => {
  const opt = buildOption(response());
  const series = opt.series as unknown as { name: string; connectNulls: boolean; data: [string, number | null][]; markLine?: unknown }[];
  it("draws one line per investment, labelled by ticker", () => {
    expect(series.map((s) => s.name)).toEqual(["FPH", "HNZI"]);
  });
  it("leaves market-closed days out so the line joins real observations (no false breaks)", () => {
    expect(series[1].data).toEqual([["2026-01-02", 100], ["2026-01-06", 102]]);     // no gap_dates: 05 Jan was just a holiday
    expect(breakCount(response())).toBe(0);
  });
  it("keeps an explicit null, and so a visible break, only for a genuine gap", () => {
    const r = response({ series: [{ ...response().series[1], gap_dates: ["2026-01-05"] }] });
    expect(seriesPoints(r, r.series[0])).toEqual([["2026-01-02", 100], ["2026-01-05", null], ["2026-01-06", 102]]);
    expect(breakCount(r)).toBe(1);
    expect((buildOption(r).series as unknown as { connectNulls: boolean }[])[0].connectNulls).toBe(false);   // a break is never joined up
  });
  it("tolerates a response without gap_dates", () => {
    const legacy = { investment_id: "x", name: "n", ticker: "X", values: [100, null, 102] } as never;
    expect(seriesPoints(response(), legacy)).toHaveLength(2);
  });
  it("marks the 100 baseline once", () => {
    expect(series.filter((s) => s.markLine).length).toBe(1);
  });
  it("reports start and last indexed values (start must be exactly 100)", () => {
    expect(startValues(response())).toEqual([100, 100]);
    expect(lastValues(response())).toEqual([103, 102]);
    expect(startValues(response({ series: [{ investment_id: "x", name: "n", ticker: null, values: [null, 100, 105], gap_dates: [] }] }))).toEqual([100]);
  });
  it("falls back to the name when there is no ticker and cycles colours", () => {
    const o = buildOption(response({ series: [{ investment_id: "x", name: "No ticker fund", ticker: null, values: [100, 100, 100], gap_dates: [] }] }));
    expect((o.series as { name: string }[])[0].name).toBe("No ticker fund");
    expect(colourFor(COMPARE_COLOURS.length)).toBe(COMPARE_COLOURS[0]);
  });
});

describe("sparkline", () => {
  it("returns nothing for fewer than two points", () => {
    expect(sparkSegments([])).toEqual([]);
    expect(sparkSegments([null, 5, null])).toEqual([]);
  });
  it("breaks the line at gaps instead of joining across them", () => {
    expect(sparkSegments([1, 2, 3])).toHaveLength(1);
    expect(sparkSegments([1, 2, null, 3, 4])).toHaveLength(2);
  });
  it("keeps points inside the box and handles a flat series", () => {
    for (const seg of sparkSegments([1, 5, 3], 84, 22)) {
      for (const pt of seg.split(" ")) {
        const [x, y] = pt.split(",").map(Number);
        expect(x).toBeGreaterThanOrEqual(0); expect(x).toBeLessThanOrEqual(84);
        expect(y).toBeGreaterThanOrEqual(0); expect(y).toBeLessThanOrEqual(22);
      }
    }
    expect(sparkSegments([7, 7, 7])).toHaveLength(1);
  });
});

describe("table sorting", () => {
  const rows = [row({ ticker: "B", total_return: 0.1 }), row({ ticker: "A", total_return: null }), row({ ticker: "C", total_return: 0.3 })];
  it("sorts descending and ascending", () => {
    expect(sortRows(rows, "total_return", -1).map((r) => r.ticker)).toEqual(["C", "B", "A"]);
    expect(sortRows(rows, "total_return", 1).map((r) => r.ticker)).toEqual(["B", "C", "A"]);
  });
  it("always sinks missing values to the bottom, whatever the direction", () => {
    expect(sortRows(rows, "total_return", -1).at(-1)!.ticker).toBe("A");
    expect(sortRows(rows, "total_return", 1).at(-1)!.ticker).toBe("A");
  });
  it("sorts by name case-insensitively and does not mutate the input", () => {
    const before = rows.map((r) => r.ticker);
    expect(sortRows(rows, "name", 1).map((r) => r.ticker)).toEqual(["A", "B", "C"]);
    expect(rows.map((r) => r.ticker)).toEqual(before);
  });
});
