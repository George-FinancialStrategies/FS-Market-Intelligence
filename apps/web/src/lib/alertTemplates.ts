/** Plain-language alert templates -> the exact condition object the server validates. Pure. */
import type { AlertCondition, AlertEvent, AlertOp, AlertStatus } from "../api/types";

export type Direction = "above" | "below";
export type Mode = "crosses" | "is";

export interface TemplateInputs {
  direction: Direction;
  mode: Mode;
  value: string;        // price / RSI level
  period: string;       // RSI period or moving-average period
  fast: string;
  slow: string;
  ma: "sma" | "ema";
}

export const DEFAULT_INPUTS: TemplateInputs = { direction: "above", mode: "crosses", value: "", period: "14", fast: "50", slow: "200", ma: "sma" };

export interface Template {
  id: string;
  label: string;
  hint: string;
  fields: ("value" | "period" | "fast" | "slow" | "ma")[];
  defaults: Partial<TemplateInputs>;
  /** Whether "every day while true" makes sense (not for two moving averages or MACD, where a cross is the point). */
  allowsState: boolean;
}

export const TEMPLATES: Template[] = [
  { id: "price", label: "Price vs a level", hint: "Close against a price you choose", fields: ["value"], defaults: {}, allowsState: true },
  { id: "rsi", label: "RSI vs a level", hint: "Overbought above 70, oversold below 30", fields: ["period", "value"], defaults: { period: "14", value: "70" }, allowsState: true },
  { id: "price_ma", label: "Price vs moving average", hint: "Close against an SMA or EMA", fields: ["ma", "period"], defaults: { ma: "sma", period: "200" }, allowsState: true },
  { id: "ma_cross", label: "Moving-average crossover", hint: "Fast against slow (golden / death cross)", fields: ["ma", "fast", "slow"], defaults: { ma: "sma", fast: "50", slow: "200" }, allowsState: false },
  { id: "macd", label: "MACD vs signal line", hint: "Standard 12/26/9 MACD", fields: [], defaults: {}, allowsState: false },
];

export const templateById = (id: string): Template => TEMPLATES.find((t) => t.id === id) ?? TEMPLATES[0];

const num = (s: string): number | null => {
  const t = s.trim();
  if (t === "") return null;
  const n = Number(t);
  return Number.isFinite(n) ? n : null;
};
const int = (s: string): number | null => {
  const n = num(s);
  return n !== null && Number.isInteger(n) ? n : null;
};

export interface Built { condition?: AlertCondition; error?: string }

export function buildCondition(templateId: string, i: TemplateInputs): Built {
  const t = templateById(templateId);
  const mode: Mode = t.allowsState ? i.mode : "crosses";
  const op: AlertOp = mode === "crosses" ? (i.direction === "above" ? "crosses_above" : "crosses_below") : (i.direction === "above" ? "is_above" : "is_below");
  const period = (s: string, label: string): number | string => {
    const n = int(s);
    return n === null || n < 2 || n > 500 ? `${label} must be a whole number from 2 to 500` : n;
  };

  switch (t.id) {
    case "price": {
      const v = num(i.value);
      if (v === null) return { error: "Enter a price" };
      if (v <= 0) return { error: "Price must be above zero" };
      return { condition: { left: { series: "close" }, op, right: { value: v } } };
    }
    case "rsi": {
      const p = period(i.period, "RSI period");
      const v = num(i.value);
      if (typeof p === "string") return { error: p };
      if (v === null) return { error: "Enter an RSI level" };
      if (v < 0 || v > 100) return { error: "RSI level must be between 0 and 100" };
      return { condition: { left: { series: "rsi", params: [p] }, op, right: { value: v } } };
    }
    case "price_ma": {
      const p = period(i.period, "Moving-average period");
      if (typeof p === "string") return { error: p };
      return { condition: { left: { series: "close" }, op, right: { series: i.ma, params: [p] } } };
    }
    case "ma_cross": {
      const f = period(i.fast, "Fast period");
      const s = period(i.slow, "Slow period");
      if (typeof f === "string") return { error: f };
      if (typeof s === "string") return { error: s };
      if (f >= s) return { error: "Fast period must be shorter than slow period" };
      return { condition: { left: { series: i.ma, params: [f] }, op, right: { series: i.ma, params: [s] } } };
    }
    default:
      return { condition: { left: { series: "macd", params: [12, 26, 9] }, op, right: { series: "macd_signal", params: [12, 26, 9] } } };
  }
}

export function describeCondition(c: AlertCondition): string {
  const label = (r: { series: string; params?: number[] }) => {
    const names: Record<string, string> = { close: "Close", rsi: "RSI", sma: "SMA", ema: "EMA", macd: "MACD", macd_signal: "MACD signal", macd_hist: "MACD histogram" };
    const n = names[r.series] ?? r.series;
    return r.series === "macd" || r.series === "macd_signal" || !r.params?.length ? n : `${n}(${r.params.join(",")})`;
  };
  const ops: Record<AlertOp, string> = { is_above: "is above", is_below: "is below", crosses_above: "crosses above", crosses_below: "crosses below" };
  const right = "value" in c.right ? String(c.right.value) : label(c.right);
  return `${label(c.left)} ${ops[c.op]} ${right}`;
}

/** Tone and wording for a rule's status chip. A paused rule is shown as a warning, never as quietly "fine". */
export function statusTone(status: AlertStatus): "ok" | "info" | "warn" | "bad" | "neutral" {
  switch (status) {
    case "ok": return "ok";
    case "waiting": return "info";
    case "skipped_stale": return "warn";
    case "skipped_no_data": return "warn";
    case "error": return "bad";
    default: return "neutral";
  }
}

/** Ids of events not seen before. The first poll only records what exists, so opening the app never toasts old alerts. */
export function newEventIds(seen: Set<number> | null, events: Pick<AlertEvent, "id">[]): number[] {
  return seen === null ? [] : events.filter((e) => !seen.has(e.id)).map((e) => e.id);
}
