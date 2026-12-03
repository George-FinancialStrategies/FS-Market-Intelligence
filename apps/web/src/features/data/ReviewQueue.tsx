import { useState } from "react";
import { api } from "../../api/client";
import type { ReviewDecision, ReviewItem } from "../../api/types";
import { useAsync } from "../../lib/useAsync";
import { venueLabel } from "../../lib/venues";
import { useUi } from "../../state/workspace";

type Side = { fs_name: string; type: string; currency: string; venue_mic: string | null; ticker: string | null; isin: string | null };

/** Which identifying fields differ between the incoming row and the closest existing investment. */
export function diffFields(row: Side, cand: Side | null): Set<keyof Side> {
  const out = new Set<keyof Side>();
  if (!cand) return out;
  for (const k of ["type", "currency", "venue_mic", "ticker", "isin"] as const) {
    const a = (row[k] ?? "").toString().toUpperCase();
    const b = (cand[k] ?? "").toString().toUpperCase();
    if (a && b && a !== b) out.add(k);
    if (k === "isin" && (!!a !== !!b)) out.add(k);
  }
  return out;
}

function Fields({ s, diff }: { s: Side; diff: Set<keyof Side> }) {
  const cell = (k: keyof Side, label: string, v: string | null) => (
    <div className={diff.has(k) ? "diff" : ""}><span className="sub">{label}</span> {v || "–"}</div>
  );
  return (
    <div className="review-side">
      <strong>{s.fs_name}</strong>
      {cell("ticker", "Ticker", s.ticker)}
      {cell("venue_mic", "Venue", s.venue_mic ? venueLabel(s.venue_mic) : null)}
      {cell("currency", "Currency", s.currency)}
      {cell("type", "Type", s.type)}
      {cell("isin", "ISIN", s.isin)}
    </div>
  );
}

export function ReviewQueue({ version, onChanged }: { version: number; onChanged: () => void }) {
  const { bumpWatchlists, toast } = useUi();
  const q = useAsync(() => api.reviewQueue(), [version]);
  const [busy, setBusy] = useState<number | null>(null);
  const items = q.data?.items ?? [];
  const canResolve = q.data?.can_resolve ?? false;

  const resolve = async (item: ReviewItem, decision: ReviewDecision) => {
    setBusy(item.id);
    try {
      await api.resolveReview(item.id, decision);
      toast(decision === "create" ? "Created as a separate, pending investment" : decision === "merge" ? "Treated as the existing investment" : "Row rejected", "ok");
      bumpWatchlists();
      onChanged();
      q.reload();
    } catch (e) {
      toast(e instanceof Error ? e.message : "Could not resolve", "bad");
    } finally { setBusy(null); }
  };

  return (
    <section className="card data-card" aria-label="Import review queue">
      <h2>Import review queue {items.length > 0 && <span className="badge warn">{items.length} waiting</span>}</h2>
      <p className="sub">
        Rows whose name looks like an existing investment but whose ISIN, venue or currency does not match exactly. A person decides: they are
        never merged automatically.
      </p>
      {q.error && <div className="inline-error block" role="alert">{q.error}</div>}
      {!canResolve && items.length > 0 && <div className="sub">Only an approval editor can resolve these.</div>}
      <ul className="review-list" aria-label="Review items">
        {items.map((it) => {
          const diff = diffFields(it.row as Side, it.candidate as Side | null);
          return (
            <li key={it.id} data-testid="review-item">
              <div className="review-compare">
                <div><div className="sub">In your file{it.source_file ? ` (${it.source_file}, line ${it.row_number ?? "?"})` : ""}</div><Fields s={it.row as Side} diff={diff} /></div>
                <div className="review-score">{it.match_score !== null ? `${Math.round(it.match_score * 100)}% similar name` : ""}</div>
                <div><div className="sub">Closest existing investment</div>{it.candidate ? <Fields s={it.candidate as Side} diff={diff} /> : <span className="sub">(no longer exists)</span>}</div>
              </div>
              {diff.size > 0 && <div className="sub">Differs in: {[...diff].join(", ")}. Different venue or currency usually means a separate listing.</div>}
              <div className="btns">
                <button disabled={!canResolve || busy === it.id || !it.candidate} onClick={() => void resolve(it, "merge")}
                  title="No new investment is created; the ISIN is added to the existing one if it has none">Same investment</button>
                <button disabled={!canResolve || busy === it.id} onClick={() => void resolve(it, "create")}
                  title="Added as a separate investment, pending approval">Different investment</button>
                <button className="link danger" disabled={!canResolve || busy === it.id} onClick={() => void resolve(it, "reject")}>Reject row</button>
              </div>
            </li>
          );
        })}
        {!q.loading && items.length === 0 && <li className="sub empty-note">Nothing waiting for review.</li>}
      </ul>
    </section>
  );
}
