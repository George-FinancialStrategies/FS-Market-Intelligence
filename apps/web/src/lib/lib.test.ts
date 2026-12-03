import { describe, expect, it } from "vitest";
import type { Freshness, Provenance } from "../api/types";
import { deriveBadges, freshnessBadge, licenceBadge } from "./badges";
import { fmtDate, fmtPct, fmtPrice, fmtVolume, pctClass } from "./format";
import { INDICATOR_PRESETS, specsFor, toggle } from "./indicators";
import { fetchStart, visibleWindow } from "./ranges";
import { matchShortcut, stepIndex, type KeyLike } from "./shortcuts";
import { buildQuery } from "../api/client";

const key = (k: string, extra: Partial<KeyLike> = {}): KeyLike => ({
  key: k, ctrlKey: false, metaKey: false, altKey: false, shiftKey: false, target: null, ...extra,
});

describe("format", () => {
  it("formats prices with sensible precision and a dash for missing", () => {
    expect(fmtPrice(12.3456)).toBe("12.35");
    expect(fmtPrice(0.55719)).toBe("0.5572");
    expect(fmtPrice(null)).toBe("–");
    expect(fmtPrice(5, "NZD")).toBe("5.00 NZD");
  });
  it("formats percentages with sign and colour class", () => {
    expect(fmtPct(0.1234)).toBe("+12.34%");
    expect(fmtPct(-0.05)).toBe("-5.00%");
    expect(fmtPct(0)).toBe("0.00%");
    expect(fmtPct(undefined)).toBe("–");
    expect([pctClass(0.1), pctClass(-0.1), pctClass(0), pctClass(null)]).toEqual(["up", "down", "", ""]);
  });
  it("formats a session date without timezone drift", () => {
    expect(fmtDate("2026-11-27")).toMatch(/27/);
    expect(fmtDate("2026-11-27")).toMatch(/2026/);
    expect(fmtDate(null)).toBe("–");
  });
  it("abbreviates volume", () => {
    expect([fmtVolume(950), fmtVolume(12_500), fmtVolume(3_400_000), fmtVolume(2.1e9)]).toEqual(["950", "12.5K", "3.40M", "2.10B"]);
  });
});

describe("ranges", () => {
  it("always requests at least five years so the user can pan", () => {
    expect(fetchStart("1M", "2026-12-02")).toBe("2021-12-02");
    expect(fetchStart("1Y", "2026-12-02")).toBe("2021-12-02");
    expect(fetchStart("MAX", "2026-12-02")).toBe("2010-01-01");
  });
  it("clamps the visible window to the available data", () => {
    expect(visibleWindow("1M", "2020-01-01", "2026-11-27")).toEqual({ from: "2026-10-28", to: "2026-11-27" });
    expect(visibleWindow("1Y", "2026-06-01", "2026-11-27")).toEqual({ from: "2026-06-01", to: "2026-11-27" });
    expect(visibleWindow("MAX", "2015-01-05", "2026-11-27")).toEqual({ from: "2015-01-05", to: "2026-11-27" });
  });
});

describe("shortcuts", () => {
  it("Ctrl/Cmd+K opens the palette even while typing", () => {
    const input = document.createElement("input");
    expect(matchShortcut(key("k", { ctrlKey: true, target: input }))).toEqual({ type: "palette" });
    expect(matchShortcut(key("K", { metaKey: true }))).toEqual({ type: "palette" });
  });
  it("D/W/M set the timeframe and arrows step the list", () => {
    expect(matchShortcut(key("w"))).toEqual({ type: "timeframe", value: "1w" });
    expect(matchShortcut(key("M"))).toEqual({ type: "timeframe", value: "1mo" });
    expect(matchShortcut(key("ArrowDown"))).toEqual({ type: "step", delta: 1 });
    expect(matchShortcut(key("ArrowUp"))).toEqual({ type: "step", delta: -1 });
  });
  it("ignores single keys while typing or with modifiers", () => {
    const input = document.createElement("input");
    expect(matchShortcut(key("d", { target: input }))).toBeNull();
    expect(matchShortcut(key("d", { altKey: true }))).toBeNull();
    expect(matchShortcut(key("z"))).toBeNull();
  });
  it("steps through a list without wrapping", () => {
    expect(stepIndex(-1, 1, 3)).toBe(0);
    expect(stepIndex(-1, -1, 3)).toBe(2);
    expect(stepIndex(2, 1, 3)).toBe(2);
    expect(stepIndex(0, -1, 3)).toBe(0);
    expect(stepIndex(0, 1, 0)).toBe(-1);
  });
});

const prov = (over: Partial<Provenance> = {}): Provenance => ({
  source: "fixture", retrieved_at: "2026-11-27T10:05:00Z", source_timestamp: "2026-11-27T03:45:00Z",
  licence_class: "fixture", is_adjusted: true, is_delayed: true, quality_flags: [], ...over,
});
const fresh = (over: Partial<Freshness> = {}): Freshness => ({
  status: "fresh", is_stale: false, last_bar_date: "2026-11-27", expected_last_session: "2026-11-27", lag_sessions: 0,
  last_success_at: null, fetch_failing: false, backoff_until: null, reason: null, ...over,
});

describe("data-quality badges", () => {
  it("shows fresh, licence, updated and delayed for good data", () => {
    const ids = deriveBadges({ provenance: prov(), freshness: fresh() }).map((b) => b.id);
    expect(ids).toEqual(["freshness", "licence", "updated", "delayed"]);
  });
  it("marks stale data red with the number of sessions", () => {
    const b = freshnessBadge(fresh({ status: "stale", is_stale: true, lag_sessions: 2, reason: "behind" }));
    expect(b.tone).toBe("bad");
    expect(b.label).toBe("Stale · 2 sessions behind");
    expect(freshnessBadge(fresh({ status: "stale", lag_sessions: 1 })).label).toBe("Stale · 1 session behind");
  });
  it("never shows a missing-data series as fresh", () => {
    expect(freshnessBadge(null).tone).toBe("bad");
    expect(freshnessBadge(fresh({ status: "no_data" })).label).toBe("No data");
  });
  it("warns for every licence class that is not confirmed commercial", () => {
    expect(["fixture", "unconfirmed", "personal"].map((c) => licenceBadge(c)!.tone)).toEqual(["warn", "warn", "warn"]);
    expect(licenceBadge("commercial")!.tone).toBe("ok");
    expect(licenceBadge("mystery")!.tone).toBe("warn");
  });
  it("adds gap, partial-bar and refresh-failure badges", () => {
    const b = deriveBadges({
      provenance: prov(), freshness: fresh(), gaps: ["2026-09-02", "2026-09-03"], partialLastBar: true,
      fetch: { status: "failed", error: "rate_limited: slow down", backoff_until: null },
    });
    const byId = Object.fromEntries(b.map((x) => [x.id, x]));
    expect(byId.gaps.label).toBe("2 gaps");
    expect(byId.partial).toBeTruthy();
    expect(byId.fetch.tone).toBe("bad");
    expect(byId.fetch.title).toContain("rate_limited");
  });
});

describe("indicators and api helpers", () => {
  it("maps selected preset ids to the exact server specs", () => {
    expect(specsFor(["rsi", "sma50"])).toEqual(["sma:50", "rsi:14"]);
    expect(specsFor([])).toEqual([]);
  });
  it("toggles ids", () => {
    expect(toggle(["a"], "b")).toEqual(["a", "b"]);
    expect(toggle(["a", "b"], "a")).toEqual(["b"]);
  });
  it("every preset spec is unique", () => {
    const specs = INDICATOR_PRESETS.map((p) => p.spec);
    expect(new Set(specs).size).toBe(specs.length);
  });
  it("builds repeated query params and skips undefined", () => {
    expect(buildQuery({ interval: "1w", ind: ["sma:20", "rsi:14"], x: undefined, refresh: false }))
      .toBe("?interval=1w&ind=sma%3A20&ind=rsi%3A14&refresh=false");
    expect(buildQuery({})).toBe("");
  });
});
