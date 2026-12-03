import { lazy, Suspense } from "react";
import { api } from "../../api/client";
import { BadgeChip } from "../../components/QualityBadges";
import { fmtDate, fmtInstant } from "../../lib/format";
import { rangeStart, todayIso } from "../../lib/ranges";
import { useAsync } from "../../lib/useAsync";
import { rowBadges } from "../../lib/compareBadges";
import { MAX_COMPARE } from "../../state/model";
import { useUi, useWorkspace } from "../../state/workspace";
import { colourFor, lastValues } from "./comparePlan";
import { CompareTable } from "./CompareTable";

// ECharts is only loaded when the comparison view is opened.
const CompareChart = lazy(() => import("./CompareChart"));

export default function CompareView() {
  const { state, dispatch } = useWorkspace();
  const ui = useUi();
  const { ids, basis, currency } = state.compare;

  const res = useAsync(async (signal) => {
    if (ids.length === 0) return null;
    const end = todayIso();
    return api.compare({ investment_ids: ids, start: rangeStart(state.range, end), end, basis, currency }, signal);
  }, [ids.join(","), basis, currency, state.range]);

  const d = res.data;
  const last = d ? lastValues(d) : [];
  const seg = (label: string, on: boolean, onClick: () => void) => (
    <button className={on ? "on" : ""} aria-pressed={on} onClick={onClick}>{label}</button>
  );

  const addWatchlist = () => {
    const list = ui.listIds.current;
    if (list.length === 0) { ui.toast("The open watchlist is empty", "info"); return; }
    dispatch({ type: "compareAdd", ids: list });
    if (list.length + ids.length > MAX_COMPARE) ui.toast(`Comparisons are limited to ${MAX_COMPARE} investments`, "info");
  };

  return (
    <section className="compare card" aria-label="Comparison">
      <div className="compare-head">
        <div>
          <h2>Compare performance</h2>
          <div className="sub">
            {d ? <>Indexed to 100 on <strong>{fmtDate(d.window.base_date)}</strong> · to {fmtDate(d.window.end_date)} ·{" "}
              {d.currency === "NZD" ? "in NZD" : "in local currency"} · {d.basis === "total" ? "total" : "price"} return</>
              : "Choose two or more investments to see them side by side."}
          </div>
        </div>
        <div className="btns" role="group" aria-label="Comparison options">
          <div className="btns" role="group" aria-label="Basis">
            {seg("Total return", basis === "total", () => dispatch({ type: "compareSet", basis: "total" }))}
            {seg("Price return", basis === "price", () => dispatch({ type: "compareSet", basis: "price" }))}
          </div>
          <div className="btns" role="group" aria-label="Currency">
            {seg("Local", currency === "local", () => dispatch({ type: "compareSet", currency: "local" }))}
            {seg("NZD", currency === "NZD", () => dispatch({ type: "compareSet", currency: "NZD" }))}
          </div>
        </div>
      </div>

      <div className="chips-row" aria-label="Selected investments">
        {ids.map((id, i) => {
          const s = d?.series.find((x) => x.investment_id === id);
          const idx = d ? d.series.findIndex((x) => x.investment_id === id) : -1;
          return (
            <span className="cmp-chip" key={id} data-testid="cmp-chip">
              <span className="swatch" style={{ background: colourFor(idx >= 0 ? idx : i) }} aria-hidden="true" />
              <strong>{s?.ticker ?? s?.name ?? "…"}</strong>
              {idx >= 0 && last[idx] !== null && <span className="sub">{last[idx]!.toFixed(1)}</span>}
              <button className="x" aria-label={`Remove ${s?.ticker ?? "investment"} from comparison`}
                onClick={() => dispatch({ type: "compareRemove", id })}>×</button>
            </span>
          );
        })}
        <button onClick={() => ui.setPaletteOpen(true)} disabled={ids.length >= MAX_COMPARE}>＋ Add investment</button>
        <button onClick={addWatchlist} title="Add every investment in the open watchlist">＋ Open watchlist</button>
        {ids.length > 0 && <button className="link" onClick={() => dispatch({ type: "compareClear" })}>Clear</button>}
      </div>

      {res.error && (
        <div className="inline-error block" role="alert">
          <p>{res.error}</p>
          <button onClick={res.reload}>Retry</button>
        </div>
      )}

      {ids.length === 0 && (
        <div className="empty-note">No investments chosen. Use <strong>＋ Add investment</strong> or press <kbd>Ctrl</kbd> <kbd>K</kbd>.</div>
      )}

      {d && (
        <>
          {d.warnings.length > 0 && (
            <ul className="notices" role="status" aria-label="Comparison warnings">
              {d.warnings.map((w, i) => <li key={i}>{w}</li>)}
            </ul>
          )}
          <div className="compare-chart-wrap">
            <Suspense fallback={<div className="overlay">Loading chart…</div>}>
              <CompareChart data={d} />
            </Suspense>
            {res.loading && <div className="overlay">Updating…</div>}
          </div>
          <CompareTable data={d} />
          <details className="recon">
            <summary>Data sources &amp; reconciliation</summary>
            <table className="recon-table">
              <thead>
                <tr><th>Investment</th><th>Source</th><th>Licence</th><th>Retrieved</th><th>Last observation</th><th>FX</th><th>Quality</th></tr>
              </thead>
              <tbody>
                {d.table.map((r) => {
                  const m = d.meta.find((x) => x.investment_id === r.investment_id);
                  const p = m?.provenance;
                  return (
                    <tr key={r.investment_id}>
                      <td><strong>{r.ticker}</strong> {r.name}</td>
                      <td>{p ? `${p.source}${p.source_document ? ` · ${p.source_document}` : ""}` : "–"}</td>
                      <td>{p?.licence_class ?? "–"}</td>
                      <td>{p ? fmtInstant(p.retrieved_at) : "–"}</td>
                      <td>{fmtDate(r.end_date)}</td>
                      <td>{m?.fx ?? (r.local_currency === "NZD" ? "n/a" : "none")}</td>
                      <td className="dq">{rowBadges(r, m).map((b) => <BadgeChip key={b.id} badge={b} />)}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
            <p className="sub">
              Returns are computed from stored observations only. Missing dates are never filled in; a stale series ends the
              common window early and is named in the warnings above.
            </p>
          </details>
        </>
      )}
    </section>
  );
}
