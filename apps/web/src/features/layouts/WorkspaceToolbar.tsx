import type { LayoutCount } from "../../api/types";
import type { Links } from "../../state/model";
import { RANGES } from "../../lib/ranges";
import { useWorkspace } from "../../state/workspace";
import { LayoutMenu } from "./LayoutMenu";

const COUNTS: LayoutCount[] = [1, 2, 4];
const LINKS: { key: keyof Links; label: string; title: string }[] = [
  { key: "symbol", label: "Symbol", title: "Selecting an investment changes every panel" },
  { key: "timeframe", label: "Timeframe", title: "D/W/M changes every panel" },
  { key: "crosshair", label: "Crosshair", title: "Hovering one chart shows the same date on the others" },
];

export function WorkspaceToolbar() {
  const { state, dispatch } = useWorkspace();
  return (
    <div className="toolbar" role="toolbar" aria-label="Workspace">
      <div className="tabs" role="tablist" aria-label="View">
        {(["charts", "compare", "data"] as const).map((v) => (
          <button key={v} role="tab" aria-selected={state.view === v} className={state.view === v ? "on" : ""}
            title={v === "charts" ? "Charts (C toggles with Compare)" : v === "compare" ? "Compare performance (C toggles)" : "Import and export, and the import review queue"}
            onClick={() => dispatch({ type: "view", value: v })}>
            {v === "charts" ? "Charts" : v === "compare" ? "Compare" : "Data"}
          </button>
        ))}
      </div>
      {state.view === "charts" && <div className="btns" role="group" aria-label="Layout">
        {COUNTS.map((n) => (
          <button key={n} className={state.layoutCount === n ? "on" : ""} aria-pressed={state.layoutCount === n}
            aria-label={`${n} chart${n === 1 ? "" : "s"}`} title={`${n} chart${n === 1 ? "" : "s"} (${n})`}
            onClick={() => dispatch({ type: "layout", count: n })}>
            {n}
          </button>
        ))}
      </div>}
      {state.view === "charts" && <div className="btns" role="group" aria-label="Linking">
        <span className="sub">Link</span>
        {LINKS.map((l) => (
          <button key={l.key} className={state.links[l.key] ? "on" : ""} aria-pressed={state.links[l.key]} title={l.title}
            onClick={() => dispatch({ type: "link", key: l.key, value: !state.links[l.key] })}>
            {l.label}
          </button>
        ))}
      </div>}
      {state.view !== "data" && <div className="btns" role="group" aria-label="Range">
        {RANGES.map((r) => (
          <button key={r} className={r === state.range ? "on" : ""} onClick={() => dispatch({ type: "range", value: r })}>{r}</button>
        ))}
      </div>}
      <div className="spacer" />
      {state.view === "charts" && <LayoutMenu />}
    </div>
  );
}
