/** Pure translation of API bars + indicators into a declarative chart plan (no DOM, easy to test). */
import type { Bar, IndicatorSeries } from "../../api/types";
import { LINE_COLOURS } from "../../lib/indicators";

export type SeriesKind = "candles" | "area" | "line" | "histogram";

export interface PricePoint {
  time: string;
  value?: number;
  open?: number;
  high?: number;
  low?: number;
  close?: number;
  color?: string;
}

export interface SeriesPlan {
  id: string;
  label: string;
  kind: SeriesKind;
  pane: number;
  data: PricePoint[];
  options: Record<string, unknown>;
  priceScaleId?: string;
  scaleMargins?: { top: number; bottom: number };
  fixedRange?: [number, number];
  priceLines?: { price: number; color: string; title: string }[];
}

export interface ChartPlan {
  series: SeriesPlan[];
  paneStretch: number[];
  candles: boolean;
  notices: string[];
}

export const COLOURS = { up: "#2bb673", down: "#e5534b", accent: "#5b9dff", amber: "#f2c14e", violet: "#c084fc" };
const UP_FILL = "rgba(43,182,115,0.45)";
const DOWN_FILL = "rgba(229,83,75,0.45)";

export function pricePrecision(lastClose: number | undefined): { precision: number; minMove: number } {
  if (lastClose === undefined) return { precision: 2, minMove: 0.01 };
  if (lastClose < 1) return { precision: 4, minMove: 0.0001 };
  if (lastClose < 10) return { precision: 3, minMove: 0.001 };
  return { precision: 2, minMove: 0.01 };
}

export function hasFullOhlc(bars: Bar[]): boolean {
  return bars.length > 0 && bars.every((b) => b.open !== null && b.high !== null && b.low !== null);
}

export function buildPlan(bars: Bar[], indicators: IndicatorSeries[]): ChartPlan {
  const series: SeriesPlan[] = [];
  const notices: string[] = [];
  const last = bars.length ? bars[bars.length - 1].close : undefined;
  const fmt = pricePrecision(last);
  const priceFormat = { type: "price", precision: fmt.precision, minMove: fmt.minMove };
  const candles = hasFullOhlc(bars);

  if (candles) {
    series.push({
      id: "price", label: "Price", kind: "candles", pane: 0, options: {
        upColor: COLOURS.up, downColor: COLOURS.down, borderVisible: false,
        wickUpColor: COLOURS.up, wickDownColor: COLOURS.down, priceFormat,
      },
      data: bars.map((b) => ({ time: b.time, open: b.open!, high: b.high!, low: b.low!, close: b.close })),
    });
  } else {
    series.push({
      id: "price", label: "Close", kind: "area", pane: 0, options: {
        lineColor: COLOURS.accent, topColor: "rgba(91,157,255,.35)", bottomColor: "rgba(91,157,255,.02)",
        lineWidth: 2, priceFormat,
      },
      data: bars.map((b) => ({ time: b.time, value: b.close })),
    });
  }

  let colour = 0;
  let nextPane = 1;
  const stretch = [4];
  for (const ind of indicators) {
    if (ind.status !== "ok") {
      notices.push(`${ind.label}: ${ind.note ?? "unavailable"}`);
      continue;
    }
    const line = (name: string) => ind.lines.find((l) => l.name === name);
    const pts = (name: string) => (line(name)?.points ?? []).map((p) => ({ time: p.time, value: p.value }));

    if (ind.name === "sma" || ind.name === "ema") {
      series.push({ id: ind.key, label: ind.label, kind: "line", pane: 0, data: pts(ind.name), options: {
        color: LINE_COLOURS[colour++ % LINE_COLOURS.length], lineWidth: 1, priceFormat,
        lastValueVisible: false, priceLineVisible: false, title: ind.label,
      } });
    } else if (ind.name === "bbands") {
      for (const [name, color] of [["upper", COLOURS.accent], ["middle", COLOURS.amber], ["lower", COLOURS.accent]] as const) {
        series.push({ id: `${ind.key}_${name}`, label: `${ind.label} ${name}`, kind: "line", pane: 0, data: pts(name), options: {
          color, lineWidth: 1, lineStyle: name === "middle" ? 2 : 0, priceFormat,
          lastValueVisible: false, priceLineVisible: false,
        } });
      }
    } else if (ind.name === "volume") {
      series[0].scaleMargins = { top: 0.05, bottom: 0.25 };   // keep candles clear of the volume bars
      const vol = line("volume");
      series.push({
        id: ind.key, label: "Volume", kind: "histogram", pane: 0, priceScaleId: "volume",
        scaleMargins: { top: 0.78, bottom: 0 },
        data: (vol?.points ?? []).map((p) => ({ time: p.time, value: p.value, color: p.up ? UP_FILL : DOWN_FILL })),
        options: { priceFormat: { type: "volume" }, lastValueVisible: false, priceLineVisible: false },
      });
      series.push({
        id: `${ind.key}_sma`, label: `${ind.label} avg`, kind: "line", pane: 0, priceScaleId: "volume",
        scaleMargins: { top: 0.78, bottom: 0 }, data: pts("volume_sma"),
        options: { color: COLOURS.amber, lineWidth: 1, priceFormat: { type: "volume" }, lastValueVisible: false, priceLineVisible: false },
      });
    } else if (ind.name === "rsi") {
      const pane = nextPane++;
      stretch.push(1.4);
      series.push({
        id: ind.key, label: ind.label, kind: "line", pane, data: pts("rsi"), fixedRange: [0, 100],
        options: { color: COLOURS.violet, lineWidth: 1, priceFormat: { type: "price", precision: 1, minMove: 0.1 }, title: ind.label },
        priceLines: (ind.levels ?? []).map((v) => ({ price: v, color: "#5a6577", title: "" })),
      });
    } else if (ind.name === "macd") {
      const pane = nextPane++;
      stretch.push(1.6);
      const hist = (line("histogram")?.points ?? []).map((p) => ({
        time: p.time, value: p.value, color: p.value >= 0 ? UP_FILL : DOWN_FILL,
      }));
      series.push({ id: `${ind.key}_hist`, label: "Histogram", kind: "histogram", pane, data: hist,
        options: { lastValueVisible: false, priceLineVisible: false } });
      series.push({ id: `${ind.key}_macd`, label: "MACD", kind: "line", pane, data: pts("macd"),
        options: { color: COLOURS.accent, lineWidth: 1, lastValueVisible: false, priceLineVisible: false } });
      series.push({ id: `${ind.key}_signal`, label: "Signal", kind: "line", pane, data: pts("signal"),
        options: { color: COLOURS.amber, lineWidth: 1, lastValueVisible: false, priceLineVisible: false, title: ind.label } });
    } else if (ind.name === "atr") {
      const pane = nextPane++;
      stretch.push(1.2);
      series.push({ id: ind.key, label: ind.label, kind: "line", pane, data: pts("atr"),
        options: { color: COLOURS.amber, lineWidth: 1, priceFormat, title: ind.label } });
    }
  }
  return { series, paneStretch: stretch, candles, notices };
}
