import { useEffect, useState } from "react";
import { api } from "../../api/client";
import type { ApprovalItem, ApprovalStatus } from "../../api/types";
import { useAsync } from "../../lib/useAsync";
import { venueLabel } from "../../lib/venues";
import { useUi } from "../../state/workspace";

const TONE: Record<ApprovalStatus, string> = { approved: "ok", pending: "warn", rejected: "bad" };

/** Approve, reject or deactivate investments. Only approval editors can change anything. */
export function Approvals() {
  const { bumpWatchlists, toast } = useUi();
  const [status, setStatus] = useState<ApprovalStatus | "">("pending");
  const [text, setText] = useState("");
  const [query, setQuery] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  useEffect(() => { const t = setTimeout(() => setQuery(text), 250); return () => clearTimeout(t); }, [text]);
  const q = useAsync(() => api.approvals(status, query), [status, query]);
  const items = q.data?.items ?? [];
  const canEdit = q.data?.can_edit ?? false;
  const counts = q.data?.counts;

  const change = async (it: ApprovalItem, c: { status?: ApprovalStatus; active?: boolean }, done: string) => {
    setBusy(it.id);
    try {
      await api.changeApproval(it.id, c);
      toast(`${it.fs_name}: ${done}`, "ok");
      bumpWatchlists();
      q.reload();
    } catch (e) {
      toast(e instanceof Error ? e.message : "Could not change", "bad");
    } finally { setBusy(null); }
  };

  return (
    <section className="card data-card" aria-label="Investment approvals">
      <h2>Investment approvals {counts && counts.pending > 0 && <span className="badge warn">{counts.pending} pending</span>}</h2>
      <p className="sub">
        New investments start as <em>pending</em> and only <em>approved</em> ones can go into approved groups. Rejecting or deactivating keeps
        the history. Every change is recorded in the audit log.
      </p>
      <div className="btns">
        <label>Show{" "}
          <select aria-label="Status filter" value={status} onChange={(e) => setStatus(e.target.value as ApprovalStatus | "")}>
            <option value="pending">Pending{counts ? ` (${counts.pending})` : ""}</option>
            <option value="approved">Approved{counts ? ` (${counts.approved})` : ""}</option>
            <option value="rejected">Rejected{counts ? ` (${counts.rejected})` : ""}</option>
            <option value="">All</option>
          </select>
        </label>
        <input type="search" aria-label="Find investment" placeholder="Name, ticker or ISIN" value={text} onChange={(e) => setText(e.target.value)} />
      </div>
      {q.error && <div className="inline-error block" role="alert">{q.error}</div>}
      {!canEdit && q.data && <div className="sub">Only an approval editor can change these.</div>}
      <ul className="review-list" aria-label="Investments">
        {items.map((it) => (
          <li key={it.id} data-testid="approval-item">
            <div>
              <strong>{it.fs_name}</strong>{" "}
              <span className={`badge ${TONE[it.approved_status]}`}>{it.approved_status}</span>
              {!it.active && <> <span className="badge">inactive</span></>}
              <div className="sub">
                {[it.ticker, it.venue_mic ? venueLabel(it.venue_mic) : null, it.currency, it.type, it.isin, it.manager].filter(Boolean).join(" · ")}
              </div>
            </div>
            <div className="btns">
              {it.approved_status !== "approved" && (
                <button disabled={!canEdit || busy === it.id} onClick={() => void change(it, { status: "approved" }, "approved")}>Approve</button>
              )}
              {it.approved_status !== "rejected" && (
                <button className="link danger" disabled={!canEdit || busy === it.id} onClick={() => void change(it, { status: "rejected" }, "rejected")}>Reject</button>
              )}
              {it.approved_status === "rejected" && (
                <button disabled={!canEdit || busy === it.id} onClick={() => void change(it, { status: "pending" }, "returned to pending")}>Back to pending</button>
              )}
              <button className="link" disabled={!canEdit || busy === it.id}
                onClick={() => void change(it, { active: !it.active }, it.active ? "deactivated" : "reactivated")}>
                {it.active ? "Deactivate" : "Reactivate"}
              </button>
            </div>
          </li>
        ))}
        {!q.loading && items.length === 0 && <li className="sub empty-note">Nothing matches.</li>}
      </ul>
      {q.data?.truncated && <div className="sub">Showing the first {items.length}. Narrow the search to see others.</div>}
    </section>
  );
}
