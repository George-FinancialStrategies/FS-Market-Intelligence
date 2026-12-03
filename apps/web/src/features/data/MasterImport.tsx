import { useState } from "react";
import { api } from "../../api/client";
import type { MasterImportReport } from "../../api/types";
import { useUi } from "../../state/workspace";
import { Count, ReportTable } from "./ReportTable";

export function MasterImport({ onChanged }: { onChanged: () => void }) {
  const { bumpWatchlists, toast } = useUi();
  const [file, setFile] = useState<File | null>(null);
  const [report, setReport] = useState<MasterImportReport | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const run = async (dryRun: boolean) => {
    if (!file) return;
    setBusy(true);
    setError(null);
    try {
      const r = await api.importMaster(file, dryRun);
      setReport(r);
      if (!dryRun) {
        toast(`Investment master: ${r.created} new, ${r.updated} updated, ${r.queued} for review${r.errors ? `, ${r.errors} errors` : ""}`, r.errors ? "bad" : "ok");
        bumpWatchlists();
        onChanged();
      }
    } catch (e) {
      setReport(null);
      setError(e instanceof Error ? e.message : "Import failed");
    } finally { setBusy(false); }
  };

  const changes = report ? report.created + report.updated + report.queued : 0;
  return (
    <section className="card data-card" aria-label="Investment master import and export">
      <h2>Investment master</h2>

      <div className="data-block">
        <h3>Export</h3>
        <div className="btns">
          <a className="btnlike" href="/api/investments/export.csv?status=all" download data-testid="export-master-all">Everything (CSV)</a>
          <a className="btnlike" href="/api/investments/export.csv?status=approved" download data-testid="export-master-approved">Approved only (CSV)</a>
        </div>
        <p className="sub">
          “Everything” includes pending, rejected and inactive investments with their approval status, provider symbols (<code>map_…</code>
          columns) and ISINs, so it can be edited and imported back without losing anything.
        </p>
      </div>

      <div className="data-block">
        <h3>Import</h3>
        <p className="sub">
          Needs <code>fs_name</code>, <code>type</code>, <code>currency</code> and a <code>ticker</code> or <code>isin</code> (shares and ETFs also need
          <code> venue_mic</code>, such as XNZE). ISIN check digits are verified. Rows that already exist are left alone; a name that merely
          resembles an existing one goes to the review queue below and is never merged automatically.
        </p>
        <label className="field">
          <span>File</span>
          <input type="file" accept=".csv,.xlsx" aria-label="Investment master file" onChange={(e) => { setFile(e.target.files?.[0] ?? null); setReport(null); setError(null); }} />
        </label>
        <div className="btns">
          <button onClick={() => void run(true)} disabled={!file || busy}>Preview</button>
          <button className="on" onClick={() => void run(false)} disabled={!file || busy || !report || !report.dry_run || changes === 0}
            title={report?.dry_run ? "Import exactly what the preview shows" : "Run a preview first"}>
            Import
          </button>
        </div>
        {error && <div className="inline-error block" role="alert">{error}</div>}
        {report && (
          <div role="status" aria-label="Investment import result">
            <div className="badges">
              <strong>{report.dry_run ? "Preview (nothing saved yet)" : "Imported"}:</strong>
              <Count n={report.created} label="new" tone="ok" />
              <Count n={report.updated} label="updated" tone="info" />
              <Count n={report.matched} label="unchanged" tone="neutral" />
              <Count n={report.queued} label="for review" tone="warn" />
              <Count n={report.errors} label="errors" tone="bad" />
            </div>
            {!report.can_approve && (
              <div className="sub">You are not an approval editor: approval and active columns in the file are ignored, and new investments are created as pending.</div>
            )}
            <ReportTable label="Investment import rows" rows={report.rows.map((r) => ({
              key: r.line, line: r.line, status: r.status, title: `${r.name}${r.ticker ? ` (${r.ticker})` : ""}`, detail: r.message,
            }))} />
          </div>
        )}
      </div>
    </section>
  );
}
