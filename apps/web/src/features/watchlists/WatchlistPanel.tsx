import { useEffect, useState } from "react";
import { api } from "../../api/client";
import type { WatchlistItem } from "../../api/types";
import { fmtDate, fmtPct, fmtPrice, pctClass } from "../../lib/format";
import { useAsync } from "../../lib/useAsync";
import { TradingViewLink } from "../../components/TradingViewLink";
import { selectedId, useUi, useWorkspace } from "../../state/workspace";

type Mode = "idle" | "creating" | "renaming";

export function freshnessDot(item: WatchlistItem): { cls: string; title: string } {
  const f = item.freshness;
  const meta = [item.last_date ? `last bar ${fmtDate(item.last_date)}` : null, item.licence_class ? `licence: ${item.licence_class}` : null]
    .filter(Boolean).join(" · ");
  const tail = meta ? `\n${meta}` : "";
  if (item.type === "FUND") return { cls: "dot info", title: `Managed fund: staleness follows the fund's own valuation cadence${tail}` };
  if (!f || f.status === "no_data") return { cls: "dot bad", title: "No data stored yet" };
  if (f.is_stale) return { cls: "dot bad", title: `${f.reason ?? "Stale"}${tail}` };
  return { cls: "dot ok", title: `Up to date${tail}` };
}

export function WatchlistPanel() {
  const { state, dispatch } = useWorkspace();
  const { watchlistVersion, bumpWatchlists, toast, listIds } = useUi();
  const [mode, setMode] = useState<Mode>("idle");
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);

  const lists = useAsync(() => api.watchlists(), [watchlistVersion]);
  const metas = lists.data ?? [];
  const activeId = metas.some((m) => m.id === state.watchlistId) ? state.watchlistId : (metas[0]?.id ?? null);
  const meta = metas.find((m) => m.id === activeId) ?? null;

  useEffect(() => {
    if (activeId !== null && activeId !== state.watchlistId) dispatch({ type: "watchlist", id: activeId });
  }, [activeId, state.watchlistId, dispatch]);

  const list = useAsync(() => (activeId === null ? Promise.resolve(null) : api.watchlist(activeId)), [activeId, watchlistVersion]);
  const items = list.data?.items ?? [];

  useEffect(() => { listIds.current = items.map((i) => i.investment_id); }, [items, listIds]);

  const run = async (fn: () => Promise<unknown>, ok?: string) => {
    setBusy(true);
    try { await fn(); if (ok) toast(ok, "ok"); bumpWatchlists(); }
    catch (e) { toast(e instanceof Error ? e.message : "Request failed", "bad"); }
    finally { setBusy(false); }
  };

  const submit = async () => {
    const name = draft.trim();
    if (!name) { setMode("idle"); return; }
    if (mode === "creating") {
      await run(async () => { const r = await api.createWatchlist(name); dispatch({ type: "watchlist", id: r.id }); });
    } else if (meta) {
      await run(() => api.renameWatchlist(meta.id, name));
    }
    setMode("idle");
  };

  const personal = metas.filter((m) => m.kind === "personal");
  const groups = metas.filter((m) => m.kind === "approved_group");

  return (
    <section className="watchlists" aria-label="Watchlists">
      <div className="wl-head">
        <select
          aria-label="Watchlist"
          value={activeId ?? ""}
          onChange={(e) => dispatch({ type: "watchlist", id: Number(e.target.value) })}
        >
          {groups.length > 0 && (
            <optgroup label="Approved groups">
              {groups.map((m) => <option key={m.id} value={m.id}>{m.name} ({m.item_count})</option>)}
            </optgroup>
          )}
          <optgroup label="My watchlists">
            {personal.map((m) => <option key={m.id} value={m.id}>{m.name} ({m.item_count})</option>)}
          </optgroup>
        </select>
        <button title="New watchlist" aria-label="New watchlist" onClick={() => { setDraft(""); setMode("creating"); }}>＋</button>
        <button title="Refresh prices for this list" aria-label="Refresh list" disabled={busy || activeId === null}
          onClick={() => activeId !== null && run(() => api.refreshWatchlist(activeId), "Refresh requested")}>↻</button>
      </div>

      {mode !== "idle" && (
        <form className="wl-edit" onSubmit={(e) => { e.preventDefault(); void submit(); }}>
          <input autoFocus value={draft} maxLength={80} placeholder={mode === "creating" ? "New list name" : "Rename list"}
            onChange={(e) => setDraft(e.target.value)} onKeyDown={(e) => e.key === "Escape" && setMode("idle")} />
          <button type="submit">Save</button>
        </form>
      )}

      {meta && (
        <div className="wl-sub">
          {meta.kind === "approved_group" ? <span className="tag">Approved group · shared</span> : <span className="tag">Personal</span>}
          {meta.kind === "personal" && (
            <>
              <button className="link" onClick={() => { setDraft(meta.name); setMode("renaming"); }}>Rename</button>
              <button className="link danger" onClick={() => {
                if (window.confirm(`Delete “${meta.name}”?`)) void run(() => api.deleteWatchlist(meta.id), "List deleted");
              }}>Delete</button>
            </>
          )}
        </div>
      )}

      {list.error && <div className="inline-error">{list.error}</div>}
      <ul className="wl-items">
        {items.map((it) => {
          const dot = freshnessDot(it);
          const inCompare = state.view === "compare";
          const selected = inCompare ? state.compare.ids.includes(it.investment_id) : it.investment_id === selectedId(state);
          return (
            <li key={it.investment_id} className={selected ? "sel" : ""} onClick={() => dispatch(inCompare ? { type: "compareAdd", ids: [it.investment_id] } : { type: "select", id: it.investment_id })}
              data-testid={`wl-row-${it.ticker}`}>
              <span className={dot.cls} title={dot.title} aria-label={dot.title} />
              <span className="id">
                <span className="sym">{it.ticker ?? "–"}</span>
                <span className="nm" title={it.name}>{it.name}</span>
              </span>
              <span className="px">{fmtPrice(it.last_close)}</span>
              <span className={`chg ${pctClass(it.change_pct)}`}>{fmtPct(it.change_pct)}</span>
              <TradingViewLink url={it.tradingview_url} ticker={it.ticker} icon className="tvlink row" />
              {meta && (
                <button className="x" aria-label={`Remove ${it.ticker ?? it.name}`} title="Remove from list"
                  onClick={(e) => { e.stopPropagation(); void run(() => api.removeItem(meta.id, it.investment_id)); }}>×</button>
              )}
            </li>
          );
        })}
        {!list.loading && items.length === 0 && !list.error && (
          <li className="wl-empty">Empty. Press <kbd>Ctrl</kbd><kbd>K</kbd> to find an investment, then “Add to list”.</li>
        )}
      </ul>
    </section>
  );
}
