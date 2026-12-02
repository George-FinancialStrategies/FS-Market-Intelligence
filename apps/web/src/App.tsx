import { lazy, Suspense, useEffect } from "react";
import type { SearchHit } from "./api/types";
import { CommandPalette } from "./components/CommandPalette";
import { AlertDialog } from "./features/alerts/AlertDialog";
import { AlertsPanel } from "./features/alerts/AlertsPanel";
import { Header } from "./components/Header";
import { ChartGrid } from "./features/charts/ChartGrid";
import { WorkspaceToolbar } from "./features/layouts/WorkspaceToolbar";
import { WatchlistPanel } from "./features/watchlists/WatchlistPanel";
import { matchShortcut, stepIndex } from "./lib/shortcuts";
import { selectedId, useUi, useWorkspace } from "./state/workspace";

const CompareView = lazy(() => import("./features/compare/CompareView"));
const DataView = lazy(() => import("./features/data/DataView"));

export function Toasts() {
  const { toasts } = useUi();
  return (
    <div className="toasts" aria-live="polite">
      {toasts.map((t) => <div key={t.id} className={`toast ${t.tone}`}>{t.message}</div>)}
    </div>
  );
}

export function App() {
  const { state, dispatch } = useWorkspace();
  const ui = useUi();

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const a = matchShortcut(e);
      if (!a) return;
      if (a.type === "palette") { e.preventDefault(); ui.setPaletteOpen(!ui.paletteOpen); return; }
      if (a.type === "escape") { if (ui.paletteOpen) ui.setPaletteOpen(false); return; }
      if (ui.alertTarget || ui.alertsOpen) return;           // dialogs own their keys (Escape closes them)
      if (ui.paletteOpen) return;
      if (a.type === "timeframe") dispatch({ type: "timeframe", value: a.value });
      if (a.type === "layout" && state.view === "charts") dispatch({ type: "layout", count: a.count });
      if (a.type === "view") dispatch({ type: "view", value: "toggle" });
      if (a.type === "alert") {
        const id = selectedId(state);
        if (state.view === "charts" && id) { e.preventDefault(); ui.openAlertDialog(id); }
      }
      if (a.type === "step" && state.view === "charts") {
        const ids = ui.listIds.current;
        const current = selectedId(state);
        const next = ids[stepIndex(current ? ids.indexOf(current) : -1, a.delta, ids.length)];
        if (next) { e.preventDefault(); dispatch({ type: "select", id: next }); }
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [ui, dispatch, state]);

  // In the compare view the palette adds to the comparison; otherwise it picks the chart symbol.
  // (The chart panel fetches missing data on demand, so selecting is all that is needed.)
  const onPick = (hit: SearchHit) =>
    state.view === "compare" ? dispatch({ type: "compareAdd", ids: [hit.id] }) : dispatch({ type: "select", id: hit.id });

  return (
    <div className="app">
      <Header />
      <div className="body">
        <aside className="sidebar"><WatchlistPanel /></aside>
        <main className="main">
          <WorkspaceToolbar />
          {state.view === "charts" ? <ChartGrid /> : (
            <Suspense fallback={<div className="card empty">Loading…</div>}>
              {state.view === "compare" ? <CompareView /> : <DataView />}
            </Suspense>
          )}
        </main>
      </div>
      <CommandPalette onSelect={onPick} />
      <AlertsPanel />
      {ui.alertTarget && <AlertDialog key={ui.alertTarget} investmentId={ui.alertTarget} />}
      <Toasts />
    </div>
  );
}
