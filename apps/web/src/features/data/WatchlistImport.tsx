import { useState } from "react";
import { api } from "../../api/client";
import type { WatchlistImportReport } from "../../api/types";
import { useAsync } from "../../lib/useAsync";
import { useUi, useWorkspace } from "../../state/workspace";
import { Count, ReportTable } from "./ReportTable";

export function WatchlistImport() {
  const { state, dispatch } = useWorkspace();
  const { watchlistVersion, bumpWatchlists, toast } = useUi();
  const lists = useAsync(() => api.watchlists(), [watchlistVersion]);
  const metas = lists.data ?? [];
  const current = metas.find((m) => m.id === state.watchlistId) ?? metas[0] ?? null;

  const [file, setFile] = useState<File | null>(null);
  const [target, setTarget] = useState<"current" | "new">("new");
  const [newName, setNewName] = useState("Imported list");
  const [mode, setMode] = useState<"append" | "replace">("append");
  const [split, setSplit] = useState(false);
  const [report, setReport] = useState<WatchlistImportReport | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const isTxt = file?.name.toLowerCase().endsWith(".txt") ?? false;
  const reset = () => { setReport(null); setError(null); };
  const opts = (dryRun: boolean) => ({
    watchlistId: target === "current" ? current?.id ?? null : null,
    newName: target === "new" ? newName : undefined,
    mode: target === "current" ? mode : "append" as const,
    dryRun, splitSections: split && isTxt,
  });
  const ready = !!file && (target === "new" ? newName.trim().length > 0 || (split && isTxt) : !!current);

  const run = async (dryRun: boolean) => {
    if (!file) return;
    setBusy(true);
    setError(null);
    try {
      const r = await api.importWatchlist(file, opts(dryRun));
      setReport(r);
      if (!dryRun) {
        toast(`Added ${r.added} to ${r.lists.map((l) => `“${l.name}”`).join(", ")}`, r.added ? "ok" : "info");
        bumpWatchlists();
        if (r.lists[0]?.id != null) dispatch({ type: "watchlist", id: r.lists[0].id });
      }
    } catch (e) {
      setReport(null);
      setError(e instanceof Error ? e.message : "Import failed");
    } finally { setBusy(false); }
  };

  return (
    <section className="card data-card" aria-label="Watchlist import and export">
      <h2>Watchlists</h2>

      <div className="data-block">
        <h3>Export</h3>
        {current ? (
          <a className="btnlike" href={`/api/watchlists/${current.id}/export.csv`} download data-testid="export-watchlist">
            Download “{current.name}” (CSV)
          </a>
        ) : <span className="sub">No watchlist yet.</span>}
        <p className="sub">Includes ticker, name, type, venue, currency and ISIN, in list order. It imports straight back in.</p>
      </div>

      <div className="data-block">
        <h3>Import</h3>
        <p className="sub">
          CSV or Excel with a <code>ticker</code> column (add <code>venue_mic</code> or <code>isin</code> to be exact), or a
          TradingView watchlist export (<code>.txt</code>). Only investments already in the investment master can be added: nothing is created
          and nothing is guessed.
        </p>
        <label className="field">
          <span>File</span>
          <input type="file" accept=".csv,.txt,.xlsx" aria-label="Watchlist file" onChange={(e) => { setFile(e.target.files?.[0] ?? null); reset(); }} />
        </label>
        <fieldset className="radios">
          <legend>Add to</legend>
          <label>
            <input type="radio" name="wl-target" checked={target === "new"} onChange={() => { setTarget("new"); reset(); }} />
            A new list called{" "}
            <input value={newName} maxLength={80} aria-label="New list name" disabled={target !== "new"}
              onChange={(e) => { setNewName(e.target.value); reset(); }} />
          </label>
          <label>
            <input type="radio" name="wl-target" checked={target === "current"} disabled={!current}
              onChange={() => { setTarget("current"); reset(); }} />
            The open list{current ? <> “{current.name}”{current.kind === "approved_group" ? " (approved group)" : ""}</> : ""}
            {target === "current" && (
              <select value={mode} aria-label="Import mode" onChange={(e) => { setMode(e.target.value as "append" | "replace"); reset(); }}>
                <option value="append">Add to what is there</option>
                <option value="replace">Replace its contents</option>
              </select>
            )}
          </label>
        </fieldset>
        {isTxt && (
          <label className="check">
            <input type="checkbox" checked={split} onChange={(e) => { setSplit(e.target.checked); reset(); }} />
            Make one list per TradingView section (###…)
          </label>
        )}
        <div className="btns">
          <button onClick={() => void run(true)} disabled={!ready || busy}>Preview</button>
          <button className="on" onClick={() => void run(false)} disabled={!ready || busy || !report || !report.dry_run || report.added === 0}
            title={report?.dry_run ? "Import exactly what the preview shows" : "Run a preview first"}>
            Import
          </button>
          {mode === "replace" && target === "current" && <span className="bad">Replace removes the list’s current contents.</span>}
        </div>
        {error && <div className="inline-error block" role="alert">{error}</div>}
        {report && (
          <div role="status" aria-label="Watchlist import result">
            <div className="badges">
              <strong>{report.dry_run ? "Preview (nothing saved yet)" : "Imported"}:</strong>
              <Count n={report.added} label="to add" tone="ok" />
              <Count n={report.duplicates} label="already in the list" tone="neutral" />
              <Count n={report.unmatched} label="not found" tone="warn" />
              <Count n={report.ambiguous} label="ambiguous" tone="warn" />
              <Count n={report.rejected} label="rejected" tone="bad" />
            </div>
            <ReportTable label="Watchlist import rows" rows={report.rows.map((r, i) => ({
              key: i, line: r.line, status: r.status, title: r.ticker ? `${r.input} → ${r.ticker} ${r.name}` : r.input,
              detail: r.reason || (r.section ? `section ${r.section}` : ""),
            }))} />
          </div>
        )}
      </div>
    </section>
  );
}
