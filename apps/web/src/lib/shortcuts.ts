import type { LayoutCount, Timeframe } from "../api/types";

export type ShortcutAction =
  | { type: "palette" }
  | { type: "timeframe"; value: Timeframe }
  | { type: "step"; delta: 1 | -1 }
  | { type: "layout"; count: LayoutCount }
  | { type: "view" }
  | { type: "alert" }
  | { type: "escape" };

export interface KeyLike {
  key: string;
  ctrlKey: boolean;
  metaKey: boolean;
  altKey: boolean;
  shiftKey: boolean;
  target: EventTarget | null;
}

export function isTyping(target: EventTarget | null): boolean {
  const el = target as HTMLElement | null;
  if (!el || !el.tagName) return false;
  return el.tagName === "INPUT" || el.tagName === "TEXTAREA" || el.tagName === "SELECT" || el.isContentEditable === true;
}

/** Map a key event to an app action. Ctrl/Cmd+K always works; single keys are ignored while typing. */
export function matchShortcut(e: KeyLike): ShortcutAction | null {
  if ((e.ctrlKey || e.metaKey) && !e.altKey && e.key.toLowerCase() === "k") return { type: "palette" };
  if (e.key === "Escape") return { type: "escape" };
  if (e.ctrlKey || e.metaKey || e.altKey || isTyping(e.target)) return null;
  switch (e.key) {
    case "d": case "D": return { type: "timeframe", value: "1d" };
    case "w": case "W": return { type: "timeframe", value: "1w" };
    case "m": case "M": return { type: "timeframe", value: "1mo" };
    case "c": case "C": return { type: "view" };
    case "a": case "A": return { type: "alert" };
    case "1": return { type: "layout", count: 1 };
    case "2": return { type: "layout", count: 2 };
    case "4": return { type: "layout", count: 4 };
    case "ArrowDown": return { type: "step", delta: 1 };
    case "ArrowUp": return { type: "step", delta: -1 };
    default: return null;
  }
}

/** Index after stepping through a list, clamped (no wrap-around surprises). */
export function stepIndex(current: number, delta: 1 | -1, length: number): number {
  if (length === 0) return -1;
  if (current < 0) return delta === 1 ? 0 : length - 1;
  return Math.min(length - 1, Math.max(0, current + delta));
}
