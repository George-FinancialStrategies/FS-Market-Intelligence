import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { AlertEvent, NotificationPrefs } from "../../api/types";
import { desktopEnabled, desktopSupported, disableDesktop, enableDesktop, showDesktop } from "../../lib/desktopNotify";
import { useUi, WorkspaceProvider } from "../../state/workspace";
import { AlertsBell } from "./AlertsBell";
import { NotificationSettings } from "./NotificationSettings";

vi.mock("../../api/client", () => ({
  api: { alertNotifications: vi.fn(), setAlertNotifications: vi.fn(), testAlertEmail: vi.fn(), alertEvents: vi.fn() },
  ApiError: class extends Error {},
}));
import { api } from "../../api/client";
const m = vi.mocked(api);

const prefs = (over: Partial<NotificationPrefs> = {}): NotificationPrefs => ({
  email_available: true, email: null, email_enabled: false, allowed_domains: [], ...over,
});
const event = (id: number): AlertEvent => ({
  id, rule_id: 1, rule_name: "", investment_id: "i1", ticker: "FPH", bar_timestamp: "2026-12-02T00:00:00Z", source_timestamp: null,
  value: 30.5, message: `FPH closed above 30 (#${id})`, fired_at: "2026-12-03T00:00:00Z", acknowledged_at: null,
});

/** A stand-in for the browser's Notification: records what would have popped up. */
function stubNotification(permission: NotificationPermission, onRequest: NotificationPermission = permission) {
  const shown: Array<{ title: string; body?: string }> = [];
  class Fake {
    static permission = permission;
    static requestPermission = vi.fn(async () => { Fake.permission = onRequest; return onRequest; });
    constructor(title: string, o?: NotificationOptions) { shown.push({ title, body: o?.body }); }
  }
  vi.stubGlobal("Notification", Fake);
  return { shown, Fake };
}

beforeEach(() => { localStorage.clear(); vi.clearAllMocks(); m.alertNotifications.mockResolvedValue(prefs()); m.alertEvents.mockResolvedValue({ unacknowledged: 0, events: [] }); });
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

describe("desktopNotify", () => {
  it("reports unsupported browsers and never claims to be on", async () => {
    vi.stubGlobal("Notification", undefined);
    expect(desktopSupported()).toBe(false);
    expect(await enableDesktop()).toBe(false);
    expect(desktopEnabled()).toBe(false);
  });

  it("needs both the person's choice and the browser's permission", async () => {
    const { Fake } = stubNotification("default", "granted");
    expect(desktopEnabled()).toBe(false);
    expect(await enableDesktop()).toBe(true);
    expect(Fake.requestPermission).toHaveBeenCalledOnce();
    expect(desktopEnabled()).toBe(true);
    disableDesktop();
    expect(desktopEnabled()).toBe(false);
    Fake.permission = "denied";                                   // blocked later in the browser settings
    localStorage.setItem("fsmi.desktopAlerts", "1");
    expect(desktopEnabled()).toBe(false);
  });

  it("stays off when the browser refuses", async () => {
    stubNotification("default", "denied");
    expect(await enableDesktop()).toBe(false);
    expect(desktopEnabled()).toBe(false);
  });

  it("shows nothing unless enabled", async () => {
    const { shown } = stubNotification("granted");
    showDesktop("Alert: FPH", "closed above 30");
    expect(shown).toEqual([]);
    await enableDesktop();
    showDesktop("Alert: FPH", "closed above 30");
    expect(shown).toEqual([{ title: "Alert: FPH", body: "closed above 30" }]);
  });
});

describe("AlertsBell desktop notifications", () => {
  function Poke() {
    const { bumpAlerts } = useUi();
    return <button onClick={bumpAlerts}>poll</button>;
  }

  it("notifies only for alerts that arrive after the app opened", async () => {
    const { shown } = stubNotification("granted");
    await enableDesktop();
    m.alertEvents.mockResolvedValue({ unacknowledged: 1, events: [event(1)] });
    render(<WorkspaceProvider><AlertsBell /><Poke /></WorkspaceProvider>);
    await screen.findByTestId("alerts-count");
    expect(shown).toEqual([]);                                    // the existing alert is not announced again

    m.alertEvents.mockResolvedValue({ unacknowledged: 2, events: [event(1), event(2)] });
    await userEvent.click(screen.getByText("poll"));
    await waitFor(() => expect(shown).toEqual([{ title: "Alert: FPH", body: "FPH closed above 30 (#2)" }]));
  });

  it("stays quiet when desktop notifications are off", async () => {
    const { shown } = stubNotification("granted");
    m.alertEvents.mockResolvedValue({ unacknowledged: 0, events: [] });
    render(<WorkspaceProvider><AlertsBell /><Poke /></WorkspaceProvider>);
    await screen.findByTestId("alerts-bell");
    m.alertEvents.mockResolvedValue({ unacknowledged: 1, events: [event(5)] });
    await userEvent.click(screen.getByText("poll"));
    await screen.findByTestId("alerts-count");
    expect(shown).toEqual([]);
  });
});

describe("NotificationSettings", () => {
  const mount = () => render(<WorkspaceProvider><NotificationSettings /></WorkspaceProvider>);

  it("says email is not set up and disables it when the server has no mail settings", async () => {
    stubNotification("default");
    m.alertNotifications.mockResolvedValue(prefs({ email_available: false }));
    mount();
    expect(await screen.findByText(/Email is not set up on this server/)).toBeTruthy();
    expect(screen.getByLabelText("Email address")).toHaveProperty("disabled", true);
    expect(screen.getByRole("button", { name: "Switch email on" })).toHaveProperty("disabled", true);
  });

  it("saves the address and switches email on", async () => {
    stubNotification("default");
    m.setAlertNotifications.mockResolvedValue(prefs({ email: "a@firm.test", email_enabled: true }));
    mount();
    await userEvent.type(await screen.findByLabelText("Email address"), "a@firm.test");
    await userEvent.click(screen.getByRole("button", { name: "Switch email on" }));
    expect(m.setAlertNotifications).toHaveBeenCalledWith("a@firm.test", true);
  });

  it("sends a test message to the address typed, saving it first if it changed", async () => {
    stubNotification("default");
    m.alertNotifications.mockResolvedValue(prefs({ email: "old@firm.test", email_enabled: true }));
    m.setAlertNotifications.mockResolvedValue(prefs({ email: "new@firm.test", email_enabled: true }));
    m.testAlertEmail.mockResolvedValue({ sent: true });
    mount();
    const box = await screen.findByLabelText("Email address");
    await userEvent.clear(box);
    await userEvent.type(box, "new@firm.test");
    await userEvent.click(screen.getByRole("button", { name: "Send a test message" }));
    await waitFor(() => expect(m.testAlertEmail).toHaveBeenCalled());
    expect(m.setAlertNotifications).toHaveBeenCalledWith("new@firm.test", true);
  });

  it("switches desktop notifications on through the browser's permission prompt", async () => {
    const { Fake } = stubNotification("default", "granted");
    mount();
    const box = await screen.findByLabelText(/Show desktop notifications/);
    expect(box).toHaveProperty("checked", false);
    await userEvent.click(box);
    await waitFor(() => expect(box).toHaveProperty("checked", true));
    expect(Fake.requestPermission).toHaveBeenCalled();
    expect(desktopEnabled()).toBe(true);
  });

  it("cannot be switched on when the browser has blocked notifications", async () => {
    stubNotification("denied");
    mount();
    expect(await screen.findByText(/blocked for this site/)).toBeTruthy();
    expect(screen.getByLabelText(/Show desktop notifications/)).toHaveProperty("disabled", true);
  });
});
