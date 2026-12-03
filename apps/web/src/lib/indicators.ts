/** Indicator presets the UI offers. `spec` is the exact string the server API understands. */
export interface IndicatorPreset {
  id: string;
  spec: string;
  label: string;
  group: "overlay" | "pane";
}

export const INDICATOR_PRESETS: IndicatorPreset[] = [
  { id: "sma20", spec: "sma:20", label: "SMA 20", group: "overlay" },
  { id: "sma50", spec: "sma:50", label: "SMA 50", group: "overlay" },
  { id: "sma200", spec: "sma:200", label: "SMA 200", group: "overlay" },
  { id: "ema20", spec: "ema:20", label: "EMA 20", group: "overlay" },
  { id: "bb", spec: "bbands:20,2", label: "Bollinger", group: "overlay" },
  { id: "vol", spec: "volume:20", label: "Volume", group: "overlay" },
  { id: "rsi", spec: "rsi:14", label: "RSI 14", group: "pane" },
  { id: "macd", spec: "macd:12,26,9", label: "MACD", group: "pane" },
  { id: "atr", spec: "atr:14", label: "ATR 14", group: "pane" },
];

export const DEFAULT_INDICATORS = ["sma50", "sma200", "vol", "rsi"];

export function specsFor(ids: string[]): string[] {
  return INDICATOR_PRESETS.filter((p) => ids.includes(p.id)).map((p) => p.spec);
}

export function toggle(ids: string[], id: string): string[] {
  return ids.includes(id) ? ids.filter((x) => x !== id) : [...ids, id];
}

/** Distinct, colour-blind-friendly line colours on the dark theme. */
export const LINE_COLOURS = ["#f2c14e", "#5b9dff", "#c084fc", "#4fd1c5", "#ff8a5b", "#e879a8"];
