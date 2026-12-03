import { useState } from "react";
import { api } from "../../api/client";
import type { FundCadence, FundImportReport, FundRow } from "../../api/types";
import { BadgeChip } from "../../components/QualityBadges";
import { fmtDate } from "../../lib/format";
import { useAsync } from "../../lib/useAsync";
import { useUi } from "../../state/workspace";
import { Count, ReportTable } from "./ReportTable";

const CADENCES: FundCadence[] = ["daily", "weekly", "monthly", "quarterly"];

export function fundStatusBadge(f: FundRow) {
  const fr = f.freshness;
  if (fr.status === "no_data") return { id: "status", label: "No NAVs yet", tone: "bad" as const, title: "Import a file of unit prices for this fund" };
  const age = `${fr.age_days} day${fr.age_days === 1 ? "" : "s"} old`;
  return fr.is_stale
    ? { id: "status", label: `Stale · ${age}`, tone: "bad" as const, title: `Older than this fund's ${fr.stale_after_days}-day threshold` }
    : { id: "status", label: `Up to date · ${age}`, tone: "ok" as const, title: `Within this fund's ${fr.stale_after_days}-day threshold` };
}

function PolicyEditor({ fund, canEdit, defaults, onSaved }: { fund: FundRow; canEdit: boolean; defaults: Record<FundCadence, number>; onSaved: () => void }) {
  const { toast } = useUi();
  const [cadence, setCadence] = useState<FundCadence>(fund.freshness.cadence);
  const [days, setDays] = useState(String(fund.freshness.stale_after_days));
  const [busy, setBusy] = useState(false);
  const n = Number(days);
  const valid = Number.isInteger(n) && n >= 1 && n <= 400;
  const dirty = cadence !== fund.freshness.cadence || n !== fund.freshness.stale_after_days;

  const save = async () => {
    setBusy(true);
    try { await api.setFundPolicy(fund.id, cadence, n); toast(`Threshold saved for ${fund.name}`, "ok"); onSaved(); }
    catch (e) { toast(e instanceof Error ? e.message : "Could not save", "bad"); }
    finally { setBusy(false); }
  };

  return (
    <div className="policy">
      <select value={cadence} disabled={!canEdit} aria-label={`Expected cadence for ${fund.name}`}
        onChange={(e) => { const c = e.target.value as FundCadence; setCadence(c); setDays(String(defaults[c])); }}>
        {CADENCES.map((c) => <option key={c} value={c}>{c}</option>)}
      </select>
      <label>stale after <input value={days} disabled={!canEdit} inputMode="numeric" aria-label={`Stale after days for ${fund.name}`}
        onChange={(e) => setDays(e.target.value)} /> days</label>
      <button disabled={!canEdit || !dirty || !valid || busy} onClick={() => void save()} aria-label={`Save threshold for ${fund.name}`}>Save</button>
    </div>
  );
}

/** Managed funds are a separate data class: unit prices imported from a manager's file, each with its source. */
export function FundNavs() {
  const { bumpWatchlists, toast } = useUi();
  const [version, setVersion] = useState(0);
  const funds = useAsync(() => api.funds(), [version]);
  const [file, setFile] = useState<File | null>(null);
  const [source, setSource] = useState("");
  const [doc, setDoc] = useState("");
  const [report, setReport] = useState<FundImportReport | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const reset = () => { setReport(null); setError(null); };
  const canEdit = funds.data?.can_edit ?? false;

  const run = async (dryRun: boolean) => {
    if (!file) return;
    setBusy(true);
    setError(null);
    try {
      const r = await api.importFundNavs(file, { source, document: doc, dryRun });
      setReport(r);
      if (!dryRun) {
        toast(`Fund NAVs: ${r.inserted} new, ${r.updated} revised, ${r.rejected.length} rejected`, r.rejected.length ? "bad" : "ok");
        setVersion((v) => v + 1);
        bumpWatchlists();
      }
    } catch (e) {
      setReport(null);
      setError(e instanceof Error ? e.message : "Import failed");
    } finally { setBusy(false); }
  };

  const changes = report ? report.inserted + report.updated : 0;
  const list = funds.data?.funds ?? [];
  return (
    <section className="card data-card" aria-label="Managed funds">
      <h2>Managed funds</h2>
      <p className="sub">
        Unit prices come from a file supplied by the fund manager, never scraped from websites. Every NAV keeps its source and source document.
        Each fund has its own staleness threshold, because a monthly fund is not “stale” after a weekend.
      </p>
      {funds.error && <div className="inline-error block" role="alert">{funds.error}</div>}
      <div className="tablewrap">
        <table className="report-table" aria-label="Managed funds status">
          <thead><tr><th>Fund</th><th>Latest NAV</th><th>Source</th><th>Status</th><th>Staleness threshold</th></tr></thead>
          <tbody>
            {list.map((f) => (
              <tr key={f.id} data-testid={`fund-row-${f.ticker}`}>
                <td><strong>{f.ticker}</strong> {f.name}</td>
                <td>{f.last ? `${f.last.nav.toFixed(4)} on ${fmtDate(f.last.valuation_date)}` : "–"}</td>
                <td className="sub">{f.last ? `${f.last.source} · ${f.last.source_document}` : "–"}</td>
                <td><BadgeChip badge={fundStatusBadge(f)} /></td>
                <td><PolicyEditor key={`${f.id}-${f.freshness.cadence}-${f.freshness.stale_after_days}`} fund={f} canEdit={canEdit}
                  defaults={funds.data!.default_stale_days} onSaved={() => { setVersion((v) => v + 1); bumpWatchlists(); }} /></td>
              </tr>
            ))}
            {!funds.loading && list.length === 0 && (
              <tr><td colSpan={5} className="sub">No managed funds in the investment master yet. Add them with the investment master import (type FUND).</td></tr>
            )}
          </tbody>
        </table>
      </div>
      {!canEdit && list.length > 0 && <div className="sub">Only an approval editor can import NAVs or change thresholds.</div>}

      <div className="data-block">
        <h3>Import NAVs</h3>
        <p className="sub">
          CSV or Excel with <code>fund</code> (ticker, ISIN or exact name), <code>valuation_date</code> (YYYY-MM-DD or D/M/YYYY) and <code>nav</code>;
          optional <code>distribution</code>. Add <code>source</code> and <code>source_document</code> columns, or fill them in below.
        </p>
        <div className="field-row">
          <label className="field"><span>Source (if not in the file)</span>
            <input value={source} maxLength={80} placeholder="e.g. Harbour Asset Management" aria-label="Default source"
              onChange={(e) => { setSource(e.target.value); reset(); }} /></label>
          <label className="field"><span>Source document (default: the file name)</span>
            <input value={doc} maxLength={120} placeholder="e.g. unit-prices-2026-12.pdf" aria-label="Default source document"
              onChange={(e) => { setDoc(e.target.value); reset(); }} /></label>
        </div>
        <label className="field"><span>File</span>
          <input type="file" accept=".csv,.xlsx" aria-label="Fund NAV file" disabled={!canEdit}
            onChange={(e) => { setFile(e.target.files?.[0] ?? null); reset(); }} /></label>
        <div className="btns">
          <button onClick={() => void run(true)} disabled={!file || busy || !canEdit}>Preview</button>
          <button className="on" onClick={() => void run(false)} disabled={!file || busy || !canEdit || !report || !report.dry_run || changes === 0}
            title={report?.dry_run ? "Import exactly what the preview shows" : "Run a preview first"}>Import</button>
        </div>
        {error && <div className="inline-error block" role="alert">{error}</div>}
        {report && (
          <div role="status" aria-label="Fund NAV import result">
            <div className="badges">
              <strong>{report.dry_run ? "Preview (nothing saved yet)" : "Imported"}:</strong>
              <Count n={report.inserted} label="new" tone="ok" />
              <Count n={report.updated} label="revised" tone="info" />
              <Count n={report.unchanged} label="unchanged" tone="neutral" />
              <Count n={report.rejected.length} label="rejected" tone="bad" />
            </div>
            {report.rejected.length > 0 && (
              <ReportTable label="Rejected NAV rows" rows={report.rejected.map((r, i) => ({ key: i, line: r.line, status: "rejected", title: `line ${r.line}`, detail: r.reason }))} />
            )}
          </div>
        )}
      </div>
    </section>
  );
}
