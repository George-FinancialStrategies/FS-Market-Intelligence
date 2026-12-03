import { useEffect, useState } from "react";
import { api } from "../../api/client";
import type { AlertEvent, AlertRule } from "../../api/types";
import { BadgeChip } from "../../components/QualityBadges";
import { statusTone } from "../../lib/alertTemplates";
import { fmtDate, fmtInstant } from "../../lib/format";
import { useAsync } from "../../lib/useAsync";
import { NotificationSettings } from "./NotificationSettings";
import { useUi, useWorkspace } from "../../state/workspace";

type Tab = "events" | "rules" | "notify";

/** Right-hand drawer: what fired (events) and what is being watched (rules), with the reason for any silence. */
export function AlertsPanel() {
  const { alertsOpen, setAlertsOpen, alertVersion, bumpAlerts, toast } = useUi();
  const { dispatch } = useWorkspace();
  const [tab, setTab] = useState<Tab>("events");
  const [showAcked, setShowAcked] = useState(false);
  const [busy, setBusy] = useState(false);

  const events = useAsync(() => (alertsOpen ? api.alertEvents(!showAcked) : Promise.resolve(null)), [alertsOpen, showAcked, alertVersion]);
  const rules = useAsync(() => (alertsOpen ? api.alerts() : Promise.resolve(null)), [alertsOpen, alertVersion]);

  useEffect(() => {
    if (!alertsOpen) return;
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") setAlertsOpen(false); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [alertsOpen, setAlertsOpen]);

  if (!alertsOpen) return null;

  const run = async (fn: () => Promise<unknown>, ok?: string) => {
    setBusy(true);
    try { await fn(); if (ok) toast(ok, "ok"); bumpAlerts(); }
    catch (e) { toast(e instanceof Error ? e.message : "Request failed", "bad"); }
    finally { setBusy(false); }
  };

  const checkNow = () => run(async () => {
    const s = await api.evaluateAlerts();
    const paused = (s.statuses.skipped_stale ?? 0) + (s.statuses.skipped_no_data ?? 0);
    toast(`Checked ${s.rules_checked} alert${s.rules_checked === 1 ? "" : "s"}: ${s.events_fired} new${paused ? `, ${paused} paused (stale or missing data)` : ""}`, s.events_fired ? "ok" : "info");
  });

  const open = (id: string) => { dispatch({ type: "select", id }); dispatch({ type: "view", value: "charts" }); setAlertsOpen(false); };
  const evs: AlertEvent[] = events.data?.events ?? [];
  const rs: AlertRule[] = rules.data ?? [];

  return (
    <div className="drawer-backdrop" onMouseDown={() => setAlertsOpen(false)}>
      <aside className="drawer" role="dialog" aria-label="Alerts" onMouseDown={(e) => e.stopPropagation()}>
        <div className="drawer-head">
          <h2>Alerts</h2>
          <div className="btns">
            <button onClick={checkNow} disabled={busy} title="Refresh data for alert instruments and check every rule now">Check now</button>
            <button onClick={() => setAlertsOpen(false)} aria-label="Close alerts">×</button>
          </div>
        </div>
        <div className="tabs" role="tablist" aria-label="Alerts view">
          <button role="tab" aria-selected={tab === "events"} className={tab === "events" ? "on" : ""} onClick={() => setTab("events")}>
            Events{events.data && events.data.unacknowledged > 0 ? ` (${events.data.unacknowledged})` : ""}
          </button>
          <button role="tab" aria-selected={tab === "rules"} className={tab === "rules" ? "on" : ""} onClick={() => setTab("rules")}>
            Rules{rules.data ? ` (${rs.length})` : ""}
          </button>
          <button role="tab" aria-selected={tab === "notify"} className={tab === "notify" ? "on" : ""} onClick={() => setTab("notify")}>
            Notifications
          </button>
        </div>

        {tab === "events" && (
          <div className="drawer-body">
            <div className="drawer-tools">
              <label className="check"><input type="checkbox" checked={showAcked} onChange={(e) => setShowAcked(e.target.checked)} /> Show acknowledged</label>
              <button disabled={busy || !events.data?.unacknowledged} onClick={() => void run(() => api.ackAllAlertEvents())}>Acknowledge all</button>
            </div>
            {events.error && <div className="inline-error">{events.error}</div>}
            <ul className="alert-list" aria-label="Alert events">
              {evs.map((e) => (
                <li key={e.id} className={e.acknowledged_at ? "acked" : ""} data-testid="alert-event">
                  <div className="msg">{e.message}</div>
                  <div className="sub">
                    Bar {fmtDate(e.bar_timestamp)} · source as of {fmtInstant(e.source_timestamp)} · fired {fmtInstant(e.fired_at)}
                  </div>
                  <div className="btns">
                    <button className="link" onClick={() => open(e.investment_id)}>Open {e.ticker}</button>
                    {!e.acknowledged_at && (
                      <button disabled={busy} onClick={() => void run(() => api.ackAlertEvent(e.id))}>Acknowledge</button>
                    )}
                  </div>
                </li>
              ))}
              {!events.loading && evs.length === 0 && (
                <li className="empty-note">{showAcked ? "No alerts have fired yet." : "No unacknowledged alerts."}</li>
              )}
            </ul>
          </div>
        )}

        {tab === "notify" && <NotificationSettings />}

        {tab === "rules" && (
          <div className="drawer-body">
            {rules.error && <div className="inline-error">{rules.error}</div>}
            <ul className="alert-list" aria-label="Alert rules">
              {rs.map((r) => (
                <li key={r.id} data-testid="alert-rule" className={r.enabled ? "" : "acked"}>
                  <div className="msg"><strong>{r.ticker}</strong> {r.description}</div>
                  <div className="badges">
                    <BadgeChip badge={{ id: "status", label: r.status_label, tone: statusTone(r.status), title: r.status_detail ?? r.status_label }} />
                    {r.allow_stale && <BadgeChip badge={{ id: "stale-ok", label: "Alerts on stale data", tone: "warn", title: "This rule does not pause when data is out of date" }} />}
                    {r.status_detail && r.status === "ok" && <BadgeChip badge={{ id: "detail", label: r.status_detail, tone: "neutral", title: r.status_detail }} />}
                  </div>
                  {r.status === "skipped_stale" && r.status_detail && <div className="sub">{r.status_detail}</div>}
                  <div className="sub">
                    {r.last_event ? `Last fired for bar ${fmtDate(r.last_event.bar_timestamp)}` : `Watching bars after ${fmtDate(r.armed_from)}`}
                    {r.last_checked_at ? ` · checked ${fmtInstant(r.last_checked_at)}` : ""}
                  </div>
                  <div className="btns">
                    <button disabled={busy} onClick={() => void run(() => api.updateAlert(r.id, { enabled: !r.enabled }))}>
                      {r.enabled ? "Switch off" : "Switch on"}
                    </button>
                    <button className="link danger" disabled={busy} aria-label={`Delete alert ${r.description}`}
                      onClick={() => { if (window.confirm(`Delete this alert?\n${r.ticker} ${r.description}`)) void run(() => api.deleteAlert(r.id), "Alert deleted"); }}>
                      Delete
                    </button>
                  </div>
                </li>
              ))}
              {!rules.loading && rs.length === 0 && (
                <li className="empty-note">No alerts yet. Open a chart and press <kbd>A</kbd> or use the 🔔 button.</li>
              )}
            </ul>
          </div>
        )}
      </aside>
    </div>
  );
}
