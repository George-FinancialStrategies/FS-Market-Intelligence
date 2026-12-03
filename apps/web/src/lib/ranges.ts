import type { RangeKey, Timeframe } from "../api/types";

export const RANGES: RangeKey[] = ["1M", "3M", "6M", "1Y", "5Y", "MAX"];
export const TIMEFRAMES: { key: Timeframe; label: string; hotkey: string }[] = [
  { key: "1d", label: "D", hotkey: "d" },
  { key: "1w", label: "W", hotkey: "w" },
  { key: "1mo", label: "M", hotkey: "m" },
];

const DAYS: Record<Exclude<RangeKey, "MAX">, number> = { "1M": 30, "3M": 91, "6M": 182, "1Y": 365, "5Y": 1826 };
export const MAX_HISTORY_START = "2010-01-01";

function iso(d: Date): string {
  return d.toISOString().slice(0, 10);
}

function minusDays(isoDate: string, days: number): string {
  const d = new Date(`${isoDate}T00:00:00Z`);
  d.setUTCDate(d.getUTCDate() - days);
  return iso(d);
}

/** How much history to request. Always >= 5 years so the user can pan beyond the visible window. */
export function fetchStart(range: RangeKey, today: string): string {
  return range === "MAX" ? MAX_HISTORY_START : minusDays(today, DAYS["5Y"]);
}

/** Start date of the comparison window for a range button (the server rebases to 100 at the first common date on/after it). */
export function rangeStart(range: RangeKey, today: string): string {
  return range === "MAX" ? MAX_HISTORY_START : minusDays(today, DAYS[range]);
}

/** Visible window on the time scale for a range button, clamped to the available data. */
export function visibleWindow(range: RangeKey, firstBar: string, lastBar: string): { from: string; to: string } {
  if (range === "MAX") return { from: firstBar, to: lastBar };
  const from = minusDays(lastBar, DAYS[range]);
  return { from: from < firstBar ? firstBar : from, to: lastBar };
}

export function todayIso(now: Date = new Date()): string {
  return iso(now);
}
