import { useState } from "react";
import { BadgeChip } from "../../components/QualityBadges";
import type { Tone } from "../../lib/badges";

export interface ReportLine {
  key: string | number;
  line: number;
  status: string;
  title: string;
  detail: string;
}

export const STATUS_TONE: Record<string, Tone> = {
  created: "ok", added: "ok", updated: "info", matched: "neutral", duplicate: "neutral",
  queued: "warn", unmatched: "warn", ambiguous: "warn", rejected: "bad", error: "bad",
};
export const STATUS_LABEL: Record<string, string> = {
  created: "New", added: "Added", updated: "Updated", matched: "Unchanged", duplicate: "Already there",
  queued: "Needs review", unmatched: "Not found", ambiguous: "Ambiguous", rejected: "Rejected", error: "Error",
};
const PROBLEM = new Set(["queued", "unmatched", "ambiguous", "rejected", "error"]);

/** Row-by-row result of an import (or its preview). Problems can be isolated so they are not buried. */
export function ReportTable({ rows, label }: { rows: ReportLine[]; label: string }) {
  const problems = rows.filter((r) => PROBLEM.has(r.status)).length;
  const [onlyProblems, setOnlyProblems] = useState(problems > 0 && rows.length > 15);
  const shown = onlyProblems ? rows.filter((r) => PROBLEM.has(r.status)) : rows;
  return (
    <div className="report">
      {problems > 0 && (
        <label className="check">
          <input type="checkbox" checked={onlyProblems} onChange={(e) => setOnlyProblems(e.target.checked)} />
          Show only the {problems} row{problems === 1 ? "" : "s"} that need attention
        </label>
      )}
      <div className="tablewrap">
        <table className="report-table" aria-label={label}>
          <thead><tr><th>Line</th><th>Result</th><th>Row</th><th>Detail</th></tr></thead>
          <tbody>
            {shown.map((r) => (
              <tr key={r.key} data-status={r.status}>
                <td className="num">{r.line}</td>
                <td><BadgeChip badge={{ id: r.status, label: STATUS_LABEL[r.status] ?? r.status, tone: STATUS_TONE[r.status] ?? "neutral", title: r.status }} /></td>
                <td>{r.title}</td>
                <td className="sub">{r.detail}</td>
              </tr>
            ))}
            {shown.length === 0 && <tr><td colSpan={4} className="sub">Nothing to show.</td></tr>}
          </tbody>
        </table>
      </div>
    </div>
  );
}

export function Count({ n, label, tone }: { n: number; label: string; tone: Tone }) {
  return n > 0 ? <BadgeChip badge={{ id: label, label: `${n} ${label}`, tone, title: label }} /> : null;
}
