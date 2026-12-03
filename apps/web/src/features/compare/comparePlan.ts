/** Pure builder for the indexed-to-100 comparison chart (Apache ECharts option). No DOM. */
import type { CompareResponse } from "../../api/types";

/** Distinct on the dark theme and distinguishable without relying on hue alone (varied lightness). */
export const COMPARE_COLOURS = ["#5b9dff", "#f2c14e", "#2bb673", "#c084fc", "#ff8a5b", "#4fd1c5", "#e879a8", "#9aa7ba",
  "#8fd14f", "#d1a3ff", "#ffd479", "#78b7ff"];

export const colourFor = (i: number) => COMPARE_COLOURS[i % COMPARE_COLOURS.length];

/** First non-null indexed value of each series. After rebasing these must all be exactly 100. */
export function startValues(resp: CompareResponse): (number | null)[] {
  return resp.series.map((s) => s.values.find((v): v is number => v !== null) ?? null);
}

export function lastValues(resp: CompareResponse): (number | null)[] {
  return resp.series.map((s) => [...s.values].reverse().find((v): v is number => v !== null) ?? null);
}

/** Points the chart will draw for one series. A null is kept only where data is genuinely missing. */
export function seriesPoints(resp: CompareResponse, s: CompareResponse["series"][number]): [string, number | null][] {
  const gaps = new Set(s.gap_dates ?? []);
  const out: [string, number | null][] = [];
  resp.dates.forEach((d, k) => {
    const v = s.values[k];
    // No value on a date: either the market was simply closed (leave the point out, so the line joins the two
    // real observations either side) or a session is genuinely missing (keep an explicit null: visible break).
    if (v === null && !gaps.has(d)) return;
    out.push([d, v]);
  });
  return out;
}

/** Number of visible breaks drawn (genuine gaps only). Zero for clean data, whatever the market holidays. */
export function breakCount(resp: CompareResponse): number {
  return resp.series.reduce((n, s) => n + seriesPoints(resp, s).filter(([, v]) => v === null).length, 0);
}

export function buildOption(resp: CompareResponse) {
  const label = (s: CompareResponse["series"][number]) => s.ticker || s.name;
  return {
    backgroundColor: "transparent",
    animation: false,
    textStyle: { color: "#8b97a8" },
    color: COMPARE_COLOURS,
    grid: { left: 52, right: 44, top: 16, bottom: 36 },
    tooltip: {
      trigger: "axis",
      backgroundColor: "#1d2530",
      borderColor: "#2a3442",
      textStyle: { color: "#e6ebf2" },
      valueFormatter: (v: unknown) => (typeof v === "number" ? v.toFixed(2) : "no data"),
    },
    xAxis: {
      type: "time",
      axisLine: { lineStyle: { color: "#2a3442" } },
      axisLabel: { color: "#8b97a8" },
      splitLine: { show: false },
    },
    yAxis: {
      type: "value",
      scale: true,
      axisLabel: { color: "#8b97a8", formatter: (v: number) => v.toFixed(0) },
      splitLine: { lineStyle: { color: "#1f2733" } },
    },
    dataZoom: [{ type: "inside", filterMode: "none" }],
    series: resp.series.map((s, i) => ({
      name: label(s),
      type: "line",
      showSymbol: false,
      connectNulls: false,                          // a genuine gap stays a visible break (see seriesPoints), never silently joined
      lineStyle: { width: 1.7, color: colourFor(i) },
      itemStyle: { color: colourFor(i) },
      emphasis: { focus: "series" },
      data: seriesPoints(resp, s),
      ...(i === 0
        ? { markLine: { silent: true, symbol: "none", label: { formatter: "100", color: "#8b97a8" },
            lineStyle: { color: "#5a6577", type: "dashed" }, data: [{ yAxis: 100 }] } }
        : {}),
    })),
  };
}
