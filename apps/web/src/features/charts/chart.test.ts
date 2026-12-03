import { beforeEach, describe, expect, it, vi } from "vitest";
import type { Bar, IndicatorSeries } from "../../api/types";
import { buildPlan, hasFullOhlc, pricePrecision } from "./chartPlan";

const bar = (time: string, close: number, ohl = true): Bar => ({
  time, open: ohl ? close - 1 : null, high: ohl ? close + 1 : null, low: ohl ? close - 2 : null, close,
  adjusted_close: null, volume: 1000, quality_flags: [],
});
const bars = [bar("2026-01-02", 10), bar("2026-01-05", 11), bar("2026-01-06", 12)];
const pts = (v: number[]) => v.map((value, i) => ({ time: bars[i].time, value }));

function ind(name: string, lines: IndicatorSeries["lines"], over: Partial<IndicatorSeries> = {}): IndicatorSeries {
  return { key: `${name}_x`, name, label: name.toUpperCase(), params: [], pane: "price", levels: null, warmup_bars: 0,
    status: "ok", note: null, cached: false, lines, ...over };
}

describe("buildPlan", () => {
  it("draws candles when every bar has OHLC, otherwise a close area", () => {
    expect(buildPlan(bars, []).series[0].kind).toBe("candles");
    const noOhl = [bar("2026-01-02", 1, false), bar("2026-01-05", 2, false)];
    expect(hasFullOhlc(noOhl)).toBe(false);
    const p = buildPlan(noOhl, []);
    expect(p.series[0].kind).toBe("area");
    expect(p.series[0].data[0]).toEqual({ time: "2026-01-02", value: 1 });
  });

  it("puts overlays on the price pane and oscillators in their own panes", () => {
    const plan = buildPlan(bars, [
      ind("sma", [{ name: "sma", kind: "line", points: pts([1, 2, 3]) }]),
      ind("rsi", [{ name: "rsi", kind: "line", points: pts([40, 50, 60]) }], { pane: "separate", levels: [30, 70] }),
      ind("macd", [
        { name: "macd", kind: "line", points: pts([1, 2, 3]) },
        { name: "signal", kind: "line", points: pts([1, 1, 2]) },
        { name: "histogram", kind: "histogram", points: pts([0.5, -0.2, 1]) },
      ], { pane: "separate" }),
    ]);
    const paneOf = Object.fromEntries(plan.series.map((s) => [s.id, s.pane]));
    expect(paneOf.price).toBe(0);
    expect(paneOf.sma_x).toBe(0);
    expect(paneOf.rsi_x).toBe(1);
    expect(paneOf.macd_x_macd).toBe(2);
    expect(plan.paneStretch).toHaveLength(3);
    const rsi = plan.series.find((s) => s.id === "rsi_x")!;
    expect(rsi.fixedRange).toEqual([0, 100]);
    expect(rsi.priceLines?.map((l) => l.price)).toEqual([30, 70]);
  });

  it("colours MACD histogram bars by sign", () => {
    const plan = buildPlan(bars, [ind("macd", [{ name: "histogram", kind: "histogram", points: pts([0.5, -0.2, 1]) }], { pane: "separate" })]);
    const h = plan.series.find((s) => s.id === "macd_x_hist")!;
    expect(h.data.map((d) => d.color)).toEqual([expect.stringContaining("43,182,115"), expect.stringContaining("229,83,75"), expect.stringContaining("43,182,115")]);
  });

  it("renders volume as an overlay histogram coloured by direction", () => {
    const plan = buildPlan(bars, [ind("volume", [
      { name: "volume", kind: "histogram", points: [{ time: bars[0].time, value: 5, up: true }, { time: bars[1].time, value: 6, up: false }] },
      { name: "volume_sma", kind: "line", points: pts([5]) },
    ], { pane: "separate" })]);
    const v = plan.series.find((s) => s.id === "volume_x")!;
    expect(v.pane).toBe(0);
    expect(v.priceScaleId).toBe("volume");
    expect(plan.series[0].scaleMargins!.bottom).toBeGreaterThan(1 - v.scaleMargins!.top - 0.01); // candles stay clear of volume
    expect(v.data[0].color).not.toBe(v.data[1].color);
  });

  it("reports unavailable indicators instead of drawing them", () => {
    const plan = buildPlan(bars, [ind("atr", [], { status: "unavailable", note: "needs high/low data", label: "ATR 14" })]);
    expect(plan.series).toHaveLength(1);
    expect(plan.notices).toEqual(["ATR 14: needs high/low data"]);
  });

  it("scales price precision to the instrument", () => {
    expect(pricePrecision(0.55).precision).toBe(4);
    expect(pricePrecision(5).precision).toBe(3);
    expect(pricePrecision(150).precision).toBe(2);
    expect(pricePrecision(undefined).precision).toBe(2);
  });

  it("copes with no bars at all", () => {
    const p = buildPlan([], []);
    expect(p.series[0].data).toEqual([]);
  });
});

// ---- controller, with the chart library mocked --------------------------------------------------
const calls = { crosshairSet: [] as unknown[][], crosshairCleared: 0, handler: null as null | ((p: { time?: unknown }) => void), unsubscribed: 0, addSeries: [] as { def: string; pane: number; options: Record<string, unknown> }[], removed: 0, range: null as unknown, stretch: [] as number[], priceLines: 0, destroyed: false };

vi.mock("lightweight-charts", () => {
  const mk = (name: string) => ({ name });
  return {
    CandlestickSeries: mk("candles"), AreaSeries: mk("area"), LineSeries: mk("line"), HistogramSeries: mk("histogram"),
    ColorType: { Solid: "solid" }, CrosshairMode: { Normal: 0 },
    createChart: () => ({
      addSeries: (def: { name: string }, options: Record<string, unknown>, pane: number) => {
        calls.addSeries.push({ def: def.name, pane, options });
        return { setData: vi.fn(), createPriceLine: () => { calls.priceLines++; }, priceScale: () => ({ applyOptions: vi.fn() }) };
      },
      removeSeries: () => { calls.removed++; },
      panes: () => [0, 1, 2].map((i) => ({ setStretchFactor: (f: number) => { calls.stretch[i] = f; } })),
      timeScale: () => ({ setVisibleRange: (r: unknown) => { calls.range = r; }, fitContent: vi.fn() }),
      subscribeCrosshairMove: (h: (p: { time?: unknown }) => void) => { calls.handler = h; },
      unsubscribeCrosshairMove: () => { calls.unsubscribed++; },
      setCrosshairPosition: (...a: unknown[]) => { calls.crosshairSet.push(a); },
      clearCrosshairPosition: () => { calls.crosshairCleared++; },
      remove: () => { calls.destroyed = true; },
    }),
  };
});

describe("ChartController", () => {
  beforeEach(() => { calls.crosshairSet = []; calls.crosshairCleared = 0; calls.handler = null; calls.unsubscribed = 0; calls.addSeries = []; calls.removed = 0; calls.stretch = []; calls.priceLines = 0; calls.destroyed = false; });

  it("applies a plan, replaces old series and sets pane sizes", async () => {
    const { ChartController } = await import("./chartController");
    const c = new ChartController(document.createElement("div"));
    const plan = buildPlan(bars, [ind("rsi", [{ name: "rsi", kind: "line", points: pts([40, 50, 60]) }], { pane: "separate", levels: [30, 70] })]);
    c.apply(plan);
    expect(calls.addSeries.map((s) => [s.def, s.pane])).toEqual([["candles", 0], ["line", 1]]);
    expect(calls.priceLines).toBe(2);
    expect(calls.stretch.slice(0, 2)).toEqual(plan.paneStretch);
    c.apply(plan);
    expect(calls.removed).toBe(2);                       // old series removed before new ones are added
    c.setVisibleRange("2026-01-02", "2026-01-06");
    expect(calls.range).toEqual({ from: "2026-01-02", to: "2026-01-06" });
    c.destroy();
    expect(calls.destroyed).toBe(true);
  });

  it("passes a fixed autoscale range for bounded indicators", async () => {
    const { ChartController } = await import("./chartController");
    new ChartController(document.createElement("div")).apply(
      buildPlan(bars, [ind("rsi", [{ name: "rsi", kind: "line", points: pts([40]) }], { pane: "separate" })]));
    const rsi = calls.addSeries[1].options;
    expect(typeof rsi.autoscaleInfoProvider).toBe("function");
    expect((rsi.autoscaleInfoProvider as () => unknown)()).toEqual({ priceRange: { minValue: 0, maxValue: 100 } });
  });
});

describe("ChartController crosshair linking", () => {
  const weekly = [bar("2026-11-02", 10), bar("2026-11-09", 11), bar("2026-11-16", 12)];

  async function make() {
    const { ChartController } = await import("./chartController");
    const c = new ChartController(document.createElement("div"));
    c.apply(buildPlan(weekly, []));
    return c;
  }

  it("moves the crosshair to the bar containing a linked date, at that bar's close", async () => {
    const c = await make();
    c.setCrosshair("2026-11-12");                       // a Thursday inside the week of the 9th
    expect(calls.crosshairSet).toHaveLength(1);
    expect(calls.crosshairSet[0].slice(0, 2)).toEqual([11, "2026-11-09"]);
    expect(c.crosshairTime).toBe("2026-11-09");
  });

  it("clears the crosshair for null and for dates before the first bar", async () => {
    const c = await make();
    c.setCrosshair("2026-11-12");
    c.setCrosshair(null);
    c.setCrosshair("2026-10-01");
    expect(calls.crosshairCleared).toBe(2);
    expect(c.crosshairTime).toBeNull();
  });

  it("reports user hover but not its own programmatic moves (no feedback loop)", async () => {
    const c = await make();
    const seen: (string | null)[] = [];
    c.onCrosshair((t) => seen.push(t));
    calls.handler!({ time: { year: 2026, month: 11, day: 10 } });   // the user hovers
    expect(seen).toEqual(["2026-11-10"]);
    c.setCrosshair("2026-11-12");                                    // linked move from another panel...
    calls.handler!({ time: "2026-11-09" });                          // ...whose echo event must be swallowed
    expect(seen).toEqual(["2026-11-10"]);
    calls.handler!({ time: undefined });                             // user leaves the chart
    expect(seen).toEqual(["2026-11-10", null]);
  });

  it("exposes the shown time to the UI and unsubscribes on destroy", async () => {
    const c = await make();
    const shown: (string | null)[] = [];
    c.onCrosshairShown((t) => shown.push(t));
    c.onCrosshair(() => undefined);
    calls.handler!({ time: "2026-11-16" });
    expect(shown).toEqual(["2026-11-16"]);
    c.destroy();
    expect(calls.unsubscribed).toBe(1);
  });
});
