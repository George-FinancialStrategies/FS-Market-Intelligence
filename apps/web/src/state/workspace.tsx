import { createContext, useContext, useEffect, useMemo, useReducer, useRef, useState, type ReactNode } from "react";
import type { RangeKey, SearchHit, Timeframe } from "../api/types";
import { DEFAULT_INDICATORS, INDICATOR_PRESETS, toggle } from "../lib/indicators";
import { RANGES } from "../lib/ranges";

export interface Workspace {
  selectedId: string | null;
  timeframe: Timeframe;
  range: RangeKey;
  indicators: string[];
  watchlistId: number | null;
}

export type WorkspaceAction =
  | { type: "select"; id: string | null }
  | { type: "timeframe"; value: Timeframe }
  | { type: "range"; value: RangeKey }
  | { type: "toggleIndicator"; id: string }
  | { type: "watchlist"; id: number | null };

export const INITIAL: Workspace = { selectedId: null, timeframe: "1d", range: "1Y", indicators: DEFAULT_INDICATORS, watchlistId: null };
const KEY = "fsmi.workspace.v1";
const RECENTS_KEY = "fsmi.recents.v1";

export function reducer(s: Workspace, a: WorkspaceAction): Workspace {
  switch (a.type) {
    case "select": return s.selectedId === a.id ? s : { ...s, selectedId: a.id };
    case "timeframe": return { ...s, timeframe: a.value };
    case "range": return { ...s, range: a.value };
    case "toggleIndicator": return { ...s, indicators: toggle(s.indicators, a.id) };
    case "watchlist": return { ...s, watchlistId: a.id };
  }
}

/** Defensive restore: anything malformed in storage falls back to defaults. */
export function restore(raw: string | null): Workspace {
  if (!raw) return INITIAL;
  try {
    const j = JSON.parse(raw) as Partial<Workspace>;
    const known = new Set(INDICATOR_PRESETS.map((p) => p.id));
    return {
      selectedId: typeof j.selectedId === "string" ? j.selectedId : null,
      timeframe: j.timeframe === "1w" || j.timeframe === "1mo" ? j.timeframe : "1d",
      range: RANGES.includes(j.range as RangeKey) ? (j.range as RangeKey) : INITIAL.range,
      indicators: Array.isArray(j.indicators) ? j.indicators.filter((x) => known.has(x)) : INITIAL.indicators,
      watchlistId: typeof j.watchlistId === "number" ? j.watchlistId : null,
    };
  } catch {
    return INITIAL;
  }
}

export function loadRecents(): SearchHit[] {
  try {
    const v = JSON.parse(localStorage.getItem(RECENTS_KEY) ?? "[]");
    return Array.isArray(v) ? v.slice(0, 8) : [];
  } catch {
    return [];
  }
}

export function pushRecent(hit: SearchHit): void {
  const next = [hit, ...loadRecents().filter((h) => h.id !== hit.id)].slice(0, 8);
  localStorage.setItem(RECENTS_KEY, JSON.stringify(next));
}

interface Toast { id: number; message: string; tone: "ok" | "bad" | "info" }

interface UiValue {
  paletteOpen: boolean;
  setPaletteOpen: (v: boolean) => void;
  toasts: Toast[];
  toast: (message: string, tone?: Toast["tone"]) => void;
  /** Bumped whenever a watchlist changes so panels reload. */
  watchlistVersion: number;
  bumpWatchlists: () => void;
  /** Ids of the visible watchlist rows, in order (for ArrowUp/ArrowDown stepping). */
  listIds: React.MutableRefObject<string[]>;
}

const WorkspaceCtx = createContext<{ state: Workspace; dispatch: React.Dispatch<WorkspaceAction> } | null>(null);
const UiCtx = createContext<UiValue | null>(null);

export function WorkspaceProvider({ children, initial }: { children: ReactNode; initial?: Workspace }) {
  const [state, dispatch] = useReducer(reducer, initial ?? restore(localStorage.getItem(KEY)));
  useEffect(() => localStorage.setItem(KEY, JSON.stringify(state)), [state]);
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [toasts, setToasts] = useState<Toast[]>([]);
  const [watchlistVersion, setVersion] = useState(0);
  const listIds = useRef<string[]>([]);
  const seq = useRef(0);
  const ui = useMemo<UiValue>(() => ({
    paletteOpen, setPaletteOpen, toasts, watchlistVersion, listIds,
    bumpWatchlists: () => setVersion((v) => v + 1),
    toast: (message, tone = "info") => {
      const id = ++seq.current;
      setToasts((t) => [...t, { id, message, tone }]);
      setTimeout(() => setToasts((t) => t.filter((x) => x.id !== id)), 5000);
    },
  }), [paletteOpen, toasts, watchlistVersion]);
  const value = useMemo(() => ({ state, dispatch }), [state]);
  return (
    <WorkspaceCtx.Provider value={value}>
      <UiCtx.Provider value={ui}>{children}</UiCtx.Provider>
    </WorkspaceCtx.Provider>
  );
}

export function useWorkspace() {
  const v = useContext(WorkspaceCtx);
  if (!v) throw new Error("useWorkspace outside provider");
  return v;
}

export function useUi() {
  const v = useContext(UiCtx);
  if (!v) throw new Error("useUi outside provider");
  return v;
}
