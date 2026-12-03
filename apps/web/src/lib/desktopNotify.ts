/**
 * Desktop notifications through the browser (Chrome and Edge show them as Windows toasts).
 *
 * Why the browser and not the server: the server cannot reach a person's screen, and a toast on the server's own
 * desktop would be seen by nobody. The browser only notifies while the app is open in a tab, and only on this computer;
 * for alerts when the app is closed, use email.
 *
 * The browser asks permission itself, and only in response to a click, so enabling is always a deliberate step.
 * The choice is remembered per browser in localStorage. No alert text is sent anywhere.
 */
const KEY = "fsmi.desktopAlerts";

type Api = { permission: NotificationPermission; requestPermission: () => Promise<NotificationPermission> };

function api(): Api | null {
  return typeof Notification === "undefined" ? null : (Notification as unknown as Api);
}

export function desktopSupported(): boolean {
  return api() !== null;
}

export function desktopPermission(): NotificationPermission | "unsupported" {
  return api()?.permission ?? "unsupported";
}

/** True only when the person switched it on here AND the browser still allows it. */
export function desktopEnabled(): boolean {
  try {
    return api()?.permission === "granted" && localStorage.getItem(KEY) === "1";
  } catch {
    return false;
  }
}

/** Ask the browser for permission (must be called from a click) and remember the choice. Returns whether it is now on. */
export async function enableDesktop(): Promise<boolean> {
  const n = api();
  if (!n) return false;
  const result = n.permission === "granted" ? "granted" : await n.requestPermission();
  const on = result === "granted";
  try { localStorage.setItem(KEY, on ? "1" : "0"); } catch { /* storage blocked: the switch just will not persist */ }
  return on;
}

export function disableDesktop(): void {
  try { localStorage.setItem(KEY, "0"); } catch { /* ignore */ }
}

export function showDesktop(title: string, body: string): void {
  if (!desktopEnabled()) return;
  try {
    new Notification(title, { body, tag: `fsmi-${title}-${body}`.slice(0, 120) });
  } catch {
    /* some browsers refuse the constructor (for example on mobile): the in-app toast still shows */
  }
}
