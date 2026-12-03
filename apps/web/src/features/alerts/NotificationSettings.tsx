import { useState } from "react";
import { api } from "../../api/client";
import { desktopEnabled, desktopPermission, disableDesktop, enableDesktop } from "../../lib/desktopNotify";
import { useAsync } from "../../lib/useAsync";
import { useUi } from "../../state/workspace";

/** Where alerts are delivered besides the in-app list: desktop notifications (this browser) and email. */
export function NotificationSettings() {
  const { toast } = useUi();
  const prefs = useAsync(() => api.alertNotifications(), []);
  const [address, setAddress] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [desktop, setDesktop] = useState(desktopEnabled());
  const permission = desktopPermission();

  const p = prefs.data;
  const shown = address ?? p?.email ?? "";

  const run = async (fn: () => Promise<void>) => {
    setBusy(true);
    try { await fn(); } catch (e) { toast(e instanceof Error ? e.message : "Request failed", "bad"); } finally { setBusy(false); }
  };

  const toggleDesktop = (on: boolean) => run(async () => {
    if (!on) { disableDesktop(); setDesktop(false); return; }
    const granted = await enableDesktop();
    setDesktop(granted);
    toast(granted ? "Desktop notifications are on" : "The browser did not allow notifications. Change this in the site settings.", granted ? "ok" : "bad");
  });

  const saveEmail = (enabled: boolean) => run(async () => {
    await api.setAlertNotifications(shown, enabled);
    setAddress(null);
    prefs.reload();
    toast(enabled ? "Alert emails are on" : "Alert emails are off", "ok");
  });

  const sendTest = () => run(async () => {
    if (p && shown.trim() !== (p.email ?? "")) await api.setAlertNotifications(shown, p.email_enabled);
    await api.testAlertEmail();
    prefs.reload();
    toast("Test message sent. Check your inbox.", "ok");
  });

  return (
    <div className="drawer-body" data-testid="notification-settings">
      <section aria-label="Desktop notifications">
        <h3>Desktop notifications</h3>
        <p className="sub">
          A pop-up on this computer when an alert fires, while the app is open in a browser tab. Nothing is sent anywhere.
        </p>
        {permission === "unsupported" && <div className="sub">This browser does not support notifications.</div>}
        {permission === "denied" && <div className="sub">Notifications are blocked for this site. Allow them in the browser's site settings first.</div>}
        <label className="check">
          <input type="checkbox" checked={desktop} disabled={busy || permission === "unsupported" || permission === "denied"}
            onChange={(e) => void toggleDesktop(e.target.checked)} /> Show desktop notifications on this computer
        </label>
      </section>

      <section aria-label="Email">
        <h3>Email</h3>
        {prefs.error && <div className="inline-error">{prefs.error}</div>}
        {p && !p.email_available && (
          <div className="sub">Email is not set up on this server. An administrator needs to set <code>FS_SMTP_HOST</code> and <code>FS_SMTP_FROM</code>.</div>
        )}
        <p className="sub">
          Works when the app is closed. Only new, unread alerts are sent, once each. Past alerts are never sent, and nothing is sent about data
          that was not good enough to fire a rule.
          {p && p.allowed_domains.length > 0 && <> Allowed domains: {p.allowed_domains.map((d) => `@${d}`).join(", ")}.</>}
        </p>
        <label>Send alerts to{" "}
          <input type="email" aria-label="Email address" value={shown} placeholder="you@yourfirm.co.nz" maxLength={254}
            onChange={(e) => setAddress(e.target.value)} disabled={!p?.email_available} />
        </label>
        <div className="btns">
          {p?.email_enabled ? (
            <>
              <button disabled={busy || shown.trim() === (p.email ?? "")} onClick={() => void saveEmail(true)}>Save address</button>
              <button disabled={busy} onClick={() => void saveEmail(false)}>Switch email off</button>
            </>
          ) : (
            <button disabled={busy || !p?.email_available || !shown.trim()} onClick={() => void saveEmail(true)}>Switch email on</button>
          )}
          <button className="link" disabled={busy || !p?.email_available || !shown.trim()} onClick={() => void sendTest()}>Send a test message</button>
        </div>
        {p?.email_enabled && <div className="sub">Alert emails are on for {p.email}.</div>}
      </section>
    </div>
  );
}
