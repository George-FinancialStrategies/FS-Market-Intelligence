import { useEffect, useRef, useState } from "react";
import { api } from "../../api/client";
import { useAsync } from "../../lib/useAsync";
import { toLayoutInput } from "../../state/model";
import { useUi, useWorkspace } from "../../state/workspace";

/** Saved layouts per user: load, save as new, update the loaded one, delete. */
export function LayoutMenu() {
  const { state, dispatch } = useWorkspace();
  const { layoutVersion, bumpLayouts, toast } = useUi();
  const [open, setOpen] = useState(false);
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  const list = useAsync(() => api.layouts(), [layoutVersion]);

  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent) => { if (!ref.current?.contains(e.target as Node)) setOpen(false); };
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(false); };
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", esc);
    return () => { document.removeEventListener("mousedown", close); document.removeEventListener("keydown", esc); };
  }, [open]);

  const run = async (fn: () => Promise<void>) => {
    setBusy(true);
    try { await fn(); } catch (e) { toast(e instanceof Error ? e.message : "Request failed", "bad"); } finally { setBusy(false); }
  };

  const load = (id: number) => run(async () => {
    const layout = await api.layout(id);
    dispatch({ type: "loadLayout", layout });
    if (layout.panels.some((p) => p.investment_id === null)) toast("Some panels are empty: their investment no longer exists", "info");
    setOpen(false);
  });

  const saveNew = () => run(async () => {
    const n = name.trim();
    if (!n) { toast("Give the layout a name", "bad"); return; }
    const r = await api.createLayout(toLayoutInput(state, n));
    dispatch({ type: "layoutRef", id: r.id, name: n });
    setName("");
    bumpLayouts();
    toast(`Saved layout “${n}”`, "ok");
    setOpen(false);
  });

  const update = () => run(async () => {
    if (state.layoutId === null || !state.layoutName) return;
    await api.updateLayout(state.layoutId, toLayoutInput(state, state.layoutName));
    bumpLayouts();
    toast(`Updated layout “${state.layoutName}”`, "ok");
    setOpen(false);
  });

  const remove = (id: number, n: string) => run(async () => {
    if (!window.confirm(`Delete layout “${n}”?`)) return;
    await api.deleteLayout(id);
    if (state.layoutId === id) dispatch({ type: "layoutRef", id: null, name: null });
    bumpLayouts();
  });

  const layouts = list.data ?? [];
  return (
    <div className="menu" ref={ref}>
      <button aria-haspopup="true" aria-expanded={open} onClick={() => setOpen((o) => !o)} data-testid="layouts-button">
        Layouts{state.layoutName ? `: ${state.layoutName}` : ""} ▾
      </button>
      {open && (
        <div className="popover wide" role="dialog" aria-label="Saved layouts">
          {list.error && <div className="inline-error">{list.error}</div>}
          <ul className="layout-list">
            {layouts.map((l) => (
              <li key={l.id} className={l.id === state.layoutId ? "sel" : ""}>
                <button className="link" disabled={busy} onClick={() => void load(l.id)}>{l.name}</button>
                <span className="sub">{l.panel_count}-up</span>
                <button className="x" aria-label={`Delete layout ${l.name}`} disabled={busy} onClick={() => void remove(l.id, l.name)}>×</button>
              </li>
            ))}
            {!list.loading && layouts.length === 0 && <li className="sub">No saved layouts yet.</li>}
          </ul>
          {state.layoutId !== null && state.layoutName && (
            <button disabled={busy} onClick={() => void update()}>Update “{state.layoutName}”</button>
          )}
          <form className="wl-edit" onSubmit={(e) => { e.preventDefault(); void saveNew(); }}>
            <input value={name} maxLength={80} placeholder="Save current as…" aria-label="Layout name"
              onChange={(e) => setName(e.target.value)} />
            <button type="submit" disabled={busy}>Save</button>
          </form>
        </div>
      )}
    </div>
  );
}
