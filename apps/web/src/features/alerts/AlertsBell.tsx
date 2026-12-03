import { useEffect, useRef, useState } from "react";
import { api } from "../../api/client";
import { newEventIds } from "../../lib/alertTemplates";
import { desktopEnabled, showDesktop } from "../../lib/desktopNotify";
import { useUi } from "../../state/workspace";

const POLL_MS = 60_000;

/** Bell with the unread count. Polls quietly; toasts only for alerts that arrive while the app is open. */
export function AlertsBell() {
  const { alertVersion, alertsOpen, setAlertsOpen, toast } = useUi();
  const [count, setCount] = useState<number | null>(null);
  const seen = useRef<Set<number> | null>(null);

  useEffect(() => {
    let live = true;
    const load = async () => {
      try {
        const r = await api.alertEvents(true);
        if (!live) return;
        for (const id of newEventIds(seen.current, r.events)) {
          const e = r.events.find((x) => x.id === id);
          if (e) {
            toast(`Alert: ${e.message}`, "info");
            if (desktopEnabled()) showDesktop(`Alert: ${e.ticker}`, e.message);
          }
        }
        seen.current = new Set(r.events.map((e) => e.id));
        setCount(r.unacknowledged);
      } catch {
        if (live) setCount((c) => c);            // keep the last known count if the API blips
      }
    };
    void load();
    const t = setInterval(load, POLL_MS);
    return () => { live = false; clearInterval(t); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [alertVersion]);

  return (
    <button className={`bell${alertsOpen ? " on" : ""}`} onClick={() => setAlertsOpen(!alertsOpen)} aria-haspopup="dialog"
      aria-expanded={alertsOpen} aria-label={count ? `Alerts, ${count} unread` : "Alerts"} data-testid="alerts-bell" title="Alerts">
      🔔{count ? <span className="count" data-testid="alerts-count">{count > 99 ? "99+" : count}</span> : null}
    </button>
  );
}
