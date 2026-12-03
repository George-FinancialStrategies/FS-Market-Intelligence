import { useMemo, useState } from "react";
import type { CompareResponse, CompareRow } from "../../api/types";
import { BadgeChip } from "../../components/QualityBadges";
import { TradingViewLink } from "../../components/TradingViewLink";
import { fmtDate, fmtPct, fmtPlainPct, pctClass } from "../../lib/format";
import { rowBadges } from "../../lib/compareBadges";
import { sparkSegments } from "../../lib/spark";
import { colourFor } from "./comparePlan";

type SortKey = "name" | "price_return" | "total_return" | "annualised_return" | "volatility" | "max_drawdown" | "observations";

const COLUMNS: { key: SortKey; label: string; title: string; numeric: boolean }[] = [
  { key: "name", label: "Investment", title: "Sort by name", numeric: false },
  { key: "price_return", label: "Price return", title: "P_end / P_start − 1, split-adjusted", numeric: true },
  { key: "total_return", label: "Total return", title: "Dividends and distributions reinvested (TR_t = TR_t−1 × (P_t + D_t) / P_t−1)", numeric: true },
  { key: "annualised_return", label: "Annualised", title: "(1 + total return)^(1/years) − 1. Shown only for periods of a year or more.", numeric: true },
  { key: "volatility", label: "Volatility", title: "Standard deviation of daily returns × √252 (fund NAVs: observed periodicity)", numeric: true },
  { key: "max_drawdown", label: "Max drawdown", title: "Worst peak-to-trough fall in the window", numeric: true },
  { key: "observations", label: "Obs", title: "Observation dates used in the window", numeric: true },
];

export function sortRows(rows: CompareRow[], key: SortKey, dir: 1 | -1): CompareRow[] {
  const val = (r: CompareRow): number | string | null => (key === "name" ? (r.ticker ?? r.name).toLowerCase() : r[key]);
  return [...rows].sort((a, b) => {
    const x = val(a);
    const y = val(b);
    if (x === null && y === null) return 0;
    if (x === null) return 1;                       // missing values always sink to the bottom
    if (y === null) return -1;
    return (x < y ? -1 : x > y ? 1 : 0) * dir;
  });
}

function Spark({ values, colour }: { values: (number | null)[]; colour: string }) {
  const segs = sparkSegments(values);
  return (
    <svg className="spark" viewBox="0 0 84 22" width="84" height="22" aria-hidden="true">
      {segs.map((p, i) => <polyline key={i} points={p} fill="none" stroke={colour} strokeWidth="1.5" />)}
    </svg>
  );
}

export function CompareTable({ data }: { data: CompareResponse }) {
  const [sort, setSort] = useState<{ key: SortKey; dir: 1 | -1 }>({ key: data.basis === "price" ? "price_return" : "total_return", dir: -1 });
  const rows = useMemo(() => sortRows(data.table, sort.key, sort.dir), [data.table, sort]);
  const seriesById = new Map(data.series.map((s, i) => [s.investment_id, { s, i }]));
  const metaById = new Map(data.meta.map((m) => [m.investment_id, m]));
  const charted: SortKey = data.basis === "price" ? "price_return" : "total_return";

  const header = (c: (typeof COLUMNS)[number]) => {
    const active = sort.key === c.key;
    return (
      <th key={c.key} className={c.numeric ? "num" : ""} title={c.title} aria-sort={active ? (sort.dir === 1 ? "ascending" : "descending") : "none"}>
        <button className="thbtn" onClick={() => setSort({ key: c.key, dir: active ? (sort.dir === 1 ? -1 : 1) : c.key === "name" ? 1 : -1 })}>
          {c.label}{c.key === charted ? " ●" : ""}{active ? (sort.dir === 1 ? " ▲" : " ▼") : ""}
        </button>
      </th>
    );
  };

  return (
    <div className="tablewrap">
      <table className="compare-table" data-testid="compare-table">
        <thead>
          <tr>
            {header(COLUMNS[0])}
            <th>Trend</th>
            {COLUMNS.slice(1).map(header)}
            <th>Data quality</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => {
            const entry = seriesById.get(r.investment_id);
            const badges = rowBadges(r, metaById.get(r.investment_id));
            return (
              <tr key={r.investment_id} data-testid={`compare-row-${r.ticker}`}>
                <td className="who">
                  <span className="swatch" style={{ background: colourFor(entry?.i ?? 0) }} aria-hidden="true" />
                  <span className="sym">{r.ticker ?? "–"}</span>
                  <span className="nm" title={r.name}>{r.name}</span>
                  <span className="ccy">{data.currency === "NZD" ? "NZD" : r.local_currency}</span>
                  <TradingViewLink url={r.tradingview_url} ticker={r.ticker} icon />
                </td>
                <td><Spark values={entry?.s.values ?? []} colour={colourFor(entry?.i ?? 0)} /></td>
                <td className={`num ${pctClass(r.price_return)}`} data-col="price_return">{fmtPct(r.price_return)}</td>
                <td className={`num ${pctClass(r.total_return)}`} data-col="total_return">{fmtPct(r.total_return)}</td>
                <td className={`num ${pctClass(r.annualised_return)}`} data-col="annualised_return"
                  title={r.annualised_return === null ? "Not shown for periods under one year" : undefined}>{fmtPct(r.annualised_return)}</td>
                <td className="num" data-col="volatility">{fmtPlainPct(r.volatility)}</td>
                <td className={`num ${r.max_drawdown ? "down" : ""}`} data-col="max_drawdown"
                  title={r.drawdown_peak ? `Peak ${fmtDate(r.drawdown_peak)} → trough ${fmtDate(r.drawdown_trough)}` : undefined}>{fmtPct(r.max_drawdown, 1)}</td>
                <td className="num" data-col="observations">{r.observations}</td>
                <td className="dq">{badges.map((b) => <BadgeChip key={b.id} badge={b} />)}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
