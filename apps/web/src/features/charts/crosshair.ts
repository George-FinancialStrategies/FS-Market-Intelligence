/** Crosshair linking helpers. Pure: no chart library, so the rules are unit-testable. */

/** Lightweight Charts reports time as a string, a UTC timestamp, or a {year, month, day} object. */
export type ChartTime = string | number | { year: number; month: number; day: number };

export function timeToString(t: ChartTime | undefined | null): string | null {
  if (t === undefined || t === null) return null;
  if (typeof t === "string") return t;
  if (typeof t === "number") return new Date(t * 1000).toISOString().slice(0, 10);
  const p = (n: number) => String(n).padStart(2, "0");
  return `${t.year}-${p(t.month)}-${p(t.day)}`;
}

/**
 * Index of the latest bar whose time is <= `time` (ISO dates sort lexically), or -1 if `time` is
 * earlier than every bar. A daily crosshair therefore lands on the weekly/monthly bar that contains it.
 */
export function nearestIndexAtOrBefore(times: readonly string[], time: string): number {
  let lo = 0;
  let hi = times.length - 1;
  let found = -1;
  while (lo <= hi) {
    const mid = (lo + hi) >> 1;
    if (times[mid] <= time) { found = mid; lo = mid + 1; } else { hi = mid - 1; }
  }
  return found;
}

type Listener = (time: string | null) => void;

/** Tiny pub/sub that shares a crosshair time between chart panels (never echoes to the sender). */
export class CrosshairBus {
  private listeners = new Map<string, Listener>();
  private last: string | null | undefined;

  subscribe(id: string, fn: Listener): () => void {
    this.listeners.set(id, fn);
    return () => { this.listeners.delete(id); };
  }

  publish(sourceId: string, time: string | null): void {
    if (time === this.last) return;           // de-duplicate identical consecutive positions
    this.last = time;
    for (const [id, fn] of this.listeners) if (id !== sourceId) fn(time);
  }

  /** Forget the last position (call when linking is toggled so the next move is always delivered). */
  reset(): void {
    this.last = undefined;
  }

  get size(): number {
    return this.listeners.size;
  }
}
