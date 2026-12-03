import { createContext, useContext, useEffect, useMemo, useReducer, useRef, useState, type ReactNode } from "react";
import type { SearchHit } from "../api/types";
import { CrosshairBus } from "../features/charts/crosshair";
import { reducer, restore, type Workspace, type WorkspaceAction } from "./model";

export { INITIAL, reducer, restore, selectedId } from "./model";
export type { Workspace, WorkspaceAction } from "./model";

const KEY = "fsmi.workspace.v2";
const RECENTS_KEY = "fsmi.recents.v1";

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
  /** Bumped whenever saved layouts change. */
  layoutVersion: number;
  bumpLayouts: () => void;
  /** Alerts drawer, and the investment a new-alert dialog is open for (null = closed). */
  alertsOpen: boolean;
  setAlertsOpen: (v: boolean) => void;
  alertTarget: string | null;
  openAlertDialog: (investmentId: string) => void;
  closeAlertDialog: () => void;
  /** Bumped whenever alert rules or events change so the bell and drawer reload. */
  alertVersion: number;
  bumpAlerts: () => void;
  /** Ids of the visible watchlist rows, in order (for ArrowUp/ArrowDown stepping). */
  listIds: React.MutableRefObject<string[]>;
  /** Shares the crosshair time between chart panels. */
  crosshair: CrosshairBus;
}

const WorkspaceCtx = createContext<{ state: Workspace; dispatch: React.Dispatch<WorkspaceAction> } | null>(null);
const UiCtx = createContext<UiValue | null>(null);

export function WorkspaceProvider({ children, initial }: { children: ReactNode; initial?: Workspace }) {
  const [state, dispatch] = useReducer(reducer, initial ?? restore(localStorage.getItem(KEY)));
  useEffect(() => localStorage.setItem(KEY, JSON.stringify(state)), [state]);
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [toasts, setToasts] = useState<Toast[]>([]);
  const [watchlistVersion, setWatchlistVersion] = useState(0);
  const [layoutVersion, setLayoutVersion] = useState(0);
  const [alertsOpen, setAlertsOpen] = useState(false);
  const [alertTarget, setAlertTarget] = useState<string | null>(null);
  const [alertVersion, setAlertVersion] = useState(0);
  const listIds = useRef<string[]>([]);
  const crosshair = useRef(new CrosshairBus());
  const seq = useRef(0);
  const ui = useMemo<UiValue>(() => ({
    paletteOpen, setPaletteOpen, toasts, watchlistVersion, layoutVersion, listIds, crosshair: crosshair.current,
    alertsOpen, setAlertsOpen, alertTarget, alertVersion,
    openAlertDialog: (id) => setAlertTarget(id),
    closeAlertDialog: () => setAlertTarget(null),
    bumpAlerts: () => setAlertVersion((v) => v + 1),
    bumpWatchlists: () => setWatchlistVersion((v) => v + 1),
    bumpLayouts: () => setLayoutVersion((v) => v + 1),
    toast: (message, tone = "info") => {
      const id = ++seq.current;
      setToasts((t) => [...t, { id, message, tone }]);
      setTimeout(() => setToasts((t) => t.filter((x) => x.id !== id)), 5000);
    },
  }), [paletteOpen, toasts, watchlistVersion, layoutVersion, alertsOpen, alertTarget, alertVersion]);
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
