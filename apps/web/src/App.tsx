import { useEffect } from "react";
import type { SearchHit } from "./api/types";
import { CommandPalette } from "./components/CommandPalette";
import { Header } from "./components/Header";
import { ChartPanel } from "./features/charts/ChartPanel";
import { WatchlistPanel } from "./features/watchlists/WatchlistPanel";
import { matchShortcut, stepIndex } from "./lib/shortcuts";
import { useUi, useWorkspace } from "./state/workspace";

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
      if (ui.paletteOpen) return;
      if (a.type === "timeframe") dispatch({ type: "timeframe", value: a.value });
      if (a.type === "step") {
        const ids = ui.listIds.current;
        const next = ids[stepIndex(state.selectedId ? ids.indexOf(state.selectedId) : -1, a.delta, ids.length)];
        if (next) { e.preventDefault(); dispatch({ type: "select", id: next }); }
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [ui, dispatch, state.selectedId]);

  // The chart panel fetches missing data on demand, so selecting is all that is needed.
  const onPick = (hit: SearchHit) => dispatch({ type: "select", id: hit.id });

  return (
    <div className="app">
      <Header />
      <div className="body">
        <aside className="sidebar"><WatchlistPanel /></aside>
        <main className="main">
          {state.selectedId ? (
            <ChartPanel
              key={state.selectedId}
              investmentId={state.selectedId}
              timeframe={state.timeframe}
              range={state.range}
              indicatorIds={state.indicators}
              onTimeframe={(value) => dispatch({ type: "timeframe", value })}
              onRange={(value) => dispatch({ type: "range", value })}
              onToggleIndicator={(id) => dispatch({ type: "toggleIndicator", id })}
            />
          ) : (
            <div className="card empty">
              <h2>Pick an investment</h2>
              <p>Press <kbd>Ctrl</kbd> <kbd>K</kbd> to search, or choose one from the watchlist.</p>
            </div>
          )}
        </main>
      </div>
      <CommandPalette onSelect={onPick} />
      <Toasts />
    </div>
  );
}
