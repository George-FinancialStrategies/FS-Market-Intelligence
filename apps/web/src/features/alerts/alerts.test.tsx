import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { AlertCondition, AlertEvent, AlertPreview, AlertRule } from "../../api/types";
import { buildCondition, DEFAULT_INPUTS, describeCondition, newEventIds, statusTone, TEMPLATES, type TemplateInputs } from "../../lib/alertTemplates";
import { matchShortcut } from "../../lib/shortcuts";
import { useUi, WorkspaceProvider } from "../../state/workspace";
import { AlertDialog } from "./AlertDialog";
import { AlertsBell } from "./AlertsBell";
import { AlertsPanel } from "./AlertsPanel";

vi.mock("../../api/client", () => ({
  api: {
    investment: vi.fn(), previewAlert: vi.fn(), createAlert: vi.fn(), alerts: vi.fn(), alertEvents: vi.fn(),
    ackAlertEvent: vi.fn(), ackAllAlertEvents: vi.fn(), updateAlert: vi.fn(), deleteAlert: vi.fn(), evaluateAlerts: vi.fn(),
  },
  ApiError: class extends Error {},
}));
import { api } from "../../api/client";
const m = vi.mocked(api);

const inputs = (over: Partial<TemplateInputs> = {}): TemplateInputs => ({ ...DEFAULT_INPUTS, ...over });

describe("alert templates", () => {
  it("builds a price-level rule, crossing by default", () => {
    const b = buildCondition("price", inputs({ value: "30.5" }));
    expect(b.condition).toEqual({ left: { series: "close" }, op: "crosses_above", right: { value: 30.5 } });
    expect(buildCondition("price", inputs({ value: "30", direction: "below", mode: "is" })).condition!.op).toBe("is_below");
  });

  it("builds RSI, price-vs-average, crossover and MACD rules the server accepts", () => {
    expect(buildCondition("rsi", inputs({ period: "14", value: "70" })).condition)
      .toEqual({ left: { series: "rsi", params: [14] }, op: "crosses_above", right: { value: 70 } });
    expect(buildCondition("price_ma", inputs({ ma: "ema", period: "50", direction: "below" })).condition)
      .toEqual({ left: { series: "close" }, op: "crosses_below", right: { series: "ema", params: [50] } });
    expect(buildCondition("ma_cross", inputs({ fast: "50", slow: "200" })).condition)
      .toEqual({ left: { series: "sma", params: [50] }, op: "crosses_above", right: { series: "sma", params: [200] } });
    expect(buildCondition("macd", inputs({ direction: "below" })).condition)
      .toEqual({ left: { series: "macd", params: [12, 26, 9] }, op: "crosses_below", right: { series: "macd_signal", params: [12, 26, 9] } });
  });

  it("forces crossing for templates where a crossing is the whole point", () => {
    expect(buildCondition("ma_cross", inputs({ mode: "is" })).condition!.op).toBe("crosses_above");
    expect(buildCondition("macd", inputs({ mode: "is" })).condition!.op).toBe("crosses_above");
  });

  it.each([
    ["price", { value: "" }, "Enter a price"],
    ["price", { value: "abc" }, "Enter a price"],
    ["price", { value: "-5" }, "above zero"],
    ["rsi", { value: "150" }, "between 0 and 100"],
    ["rsi", { value: "" }, "RSI level"],
    ["rsi", { value: "70", period: "1" }, "2 to 500"],
    ["rsi", { value: "70", period: "2.5" }, "whole number"],
    ["price_ma", { period: "9999" }, "2 to 500"],
    ["ma_cross", { fast: "200", slow: "50" }, "shorter"],
    ["ma_cross", { fast: "50", slow: "50" }, "shorter"],
    ["ma_cross", { fast: "x", slow: "200" }, "Fast period"],
  ])("rejects bad input for %s %j with a clear message", (id, over, msg) => {
    const b = buildCondition(id as string, inputs(over as Partial<TemplateInputs>));
    expect(b.condition).toBeUndefined();
    expect(b.error).toContain(msg);
  });

  it("describes conditions in plain words, matching the server", () => {
    const c = (x: AlertCondition) => describeCondition(x);
    expect(c({ left: { series: "close" }, op: "crosses_above", right: { value: 30 } })).toBe("Close crosses above 30");
    expect(c({ left: { series: "rsi", params: [14] }, op: "is_below", right: { value: 30 } })).toBe("RSI(14) is below 30");
    expect(c({ left: { series: "sma", params: [50] }, op: "crosses_above", right: { series: "sma", params: [200] } })).toBe("SMA(50) crosses above SMA(200)");
    expect(c({ left: { series: "macd", params: [12, 26, 9] }, op: "crosses_below", right: { series: "macd_signal", params: [12, 26, 9] } })).toBe("MACD crosses below MACD signal");
  });

  it("every template has a default build path and a hint", () => {
    for (const t of TEMPLATES) {
      expect(t.hint.length).toBeGreaterThan(5);
      const filled = inputs({ ...t.defaults, value: t.id === "price" ? "10" : (t.defaults.value ?? "") });
      expect(buildCondition(t.id, filled).condition, t.id).toBeDefined();
    }
  });

  it("shows paused rules as warnings, never as fine", () => {
    expect(statusTone("ok")).toBe("ok");
    expect(statusTone("skipped_stale")).toBe("warn");
    expect(statusTone("skipped_no_data")).toBe("warn");
    expect(statusTone("error")).toBe("bad");
    expect(statusTone("waiting")).toBe("info");
  });

  it("only treats alerts that arrive after the first poll as new", () => {
    const evs = [{ id: 1 }, { id: 2 }, { id: 3 }];
    expect(newEventIds(null, evs)).toEqual([]);                    // first load: record, do not toast history
    expect(newEventIds(new Set([1, 2]), evs)).toEqual([3]);
    expect(newEventIds(new Set([1, 2, 3]), evs)).toEqual([]);
  });

  it("A opens the alert dialog but never while typing", () => {
    const key = { key: "a", ctrlKey: false, metaKey: false, altKey: false, shiftKey: false, target: null };
    expect(matchShortcut(key)).toEqual({ type: "alert" });
    expect(matchShortcut({ ...key, target: document.createElement("input") })).toBeNull();
    expect(matchShortcut({ ...key, ctrlKey: true })).toBeNull();
  });
});

const preview = (over: Partial<AlertPreview> = {}): AlertPreview => ({
  description: "Close crosses above 30", bars_considered: 60, bars_evaluated: 59, fires: [{ bar: "2026-11-02", value: 31.2, right: 30, message: "m" }],
  skipped: {}, last_bar: "2026-12-02", stale: false, stale_reason: null, ...over,
});

const ev = (id: number, over: Partial<AlertEvent> = {}): AlertEvent => ({
  id, rule_id: 1, rule_name: "FPH close above 0.01", investment_id: "inv-1", ticker: "FPH", bar_timestamp: "2026-12-01",
  source_timestamp: "2026-12-02T03:45:00Z", value: 3.15, message: `FPH: Close 3.15 is above 0.01 on 2026-12-01 (#${id})`,
  fired_at: "2026-12-02T04:50:00Z", acknowledged_at: null, ...over,
});

const rule = (id: number, over: Partial<AlertRule> = {}): AlertRule => ({
  id, investment_id: "inv-1", ticker: "FPH", investment_name: "Fisher & Paykel", name: "n", description: "Close crosses above 30", kind: "price",
  condition: null, timeframe: "D", enabled: true, allow_stale: false, status: "ok", status_label: "Active", status_detail: null, armed_from: "2026-11-24",
  last_evaluated_bar: "2026-12-01", last_checked_at: "2026-12-02T04:50:00Z", last_event: null, ...over,
});

function Opener({ children }: { children?: React.ReactNode }) {
  const ui = useUi();
  return <><button onClick={() => ui.setAlertsOpen(true)}>open-panel</button><button onClick={() => ui.openAlertDialog("inv-1")}>open-dialog</button>{children}</>;
}

beforeEach(() => {
  localStorage.clear();
  vi.clearAllMocks();
  m.investment.mockResolvedValue({ id: "inv-1", fs_name: "Fisher & Paykel Healthcare", type: "SHARE", currency: "NZD", venue_mic: "XNZE",
    approved_status: "approved", identifiers: [{ scheme: "TICKER", value: "FPH", exchange: "XNZE", valid_to: null }], issues: [] });
  m.alertEvents.mockResolvedValue({ unacknowledged: 0, events: [] });
  m.alerts.mockResolvedValue([]);
});
afterEach(cleanup);

describe("AlertDialog", () => {
  const mount = () => render(<WorkspaceProvider><AlertDialog investmentId="inv-1" /></WorkspaceProvider>);

  it("shows the rule in plain words and blocks creation until it is valid", async () => {
    const user = userEvent.setup();
    mount();
    expect(await screen.findByText("FPH")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Create alert" }).hasAttribute("disabled")).toBe(true);
    expect(screen.getByText("Enter a price")).toBeTruthy();
    await user.type(screen.getByLabelText("Level"), "30");
    expect(screen.getByText("Close crosses above 30")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Create alert" }).hasAttribute("disabled")).toBe(false);
  });

  it("creates the alert with exactly the condition on screen, then closes", async () => {
    m.createAlert.mockResolvedValue({ id: 5 });
    const user = userEvent.setup();
    render(<WorkspaceProvider><Opener /><AlertDialog investmentId="inv-1" /></WorkspaceProvider>);
    await user.selectOptions(screen.getByLabelText("Alert type"), "rsi");
    await user.type(screen.getByLabelText("Level"), "{Control>}a{/Control}70");
    await user.selectOptions(screen.getByLabelText("Direction"), "below");
    await user.type(screen.getByLabelText("Alert name"), "RSI oversold");
    await user.click(screen.getByRole("button", { name: "Create alert" }));
    await waitFor(() => expect(m.createAlert).toHaveBeenCalledTimes(1));
    expect(m.createAlert).toHaveBeenCalledWith({
      investment_id: "inv-1", name: "RSI oversold", allow_stale: false, timeframe: "D",
      condition: { left: { series: "rsi", params: [14] }, op: "crosses_below", right: { value: 70 } },
    });
  });

  it("previews against recent history and says what it could not check", async () => {
    m.previewAlert.mockResolvedValue(preview({ skipped: { insufficient_data: 3 }, stale: true, stale_reason: "2 sessions behind" }));
    const user = userEvent.setup();
    mount();
    await user.type(await screen.findByLabelText("Level"), "30");
    await user.click(screen.getByRole("button", { name: /Test against recent history/ }));
    const box = await screen.findByRole("status", { name: "Preview" });
    expect(box.textContent).toContain("Would have fired 1 time");
    expect(box.textContent).toContain("59 could be checked");
    expect(box.textContent).toContain("3 session(s) skipped: insufficient data");
    expect(within(box).getByText("Data is stale right now")).toBeTruthy();
    expect(box.textContent).toContain("will not report this history again");
    expect(m.previewAlert).toHaveBeenCalledWith("inv-1", { left: { series: "close" }, op: "crosses_above", right: { value: 30 } }, "D");
  });

  it("offers weekly bars for a share and sends the choice with the preview and the alert", async () => {
    m.previewAlert.mockResolvedValue(preview());
    m.createAlert.mockResolvedValue({ id: 8 });
    const user = userEvent.setup();
    mount();
    await user.type(await screen.findByLabelText("Level"), "30");
    await user.selectOptions(screen.getByLabelText("Check on"), "W");
    expect(screen.getByText(/Checked once a week/)).toBeTruthy();
    await user.click(screen.getByRole("button", { name: /Test against recent history/ }));
    await waitFor(() => expect(m.previewAlert).toHaveBeenCalledWith("inv-1", expect.anything(), "W"));
    expect((await screen.findByRole("status", { name: "Preview" })).textContent).toContain("weeks");
    await user.click(screen.getByRole("button", { name: "Create alert" }));
    await waitFor(() => expect(m.createAlert).toHaveBeenCalledWith(expect.objectContaining({ timeframe: "W" })));
  });

  it("changing the timeframe clears an old preview", async () => {
    m.previewAlert.mockResolvedValue(preview());
    const user = userEvent.setup();
    mount();
    await user.type(await screen.findByLabelText("Level"), "30");
    await user.click(screen.getByRole("button", { name: /Test against recent history/ }));
    await screen.findByRole("status", { name: "Preview" });
    await user.selectOptions(screen.getByLabelText("Check on"), "W");
    expect(screen.queryByRole("status", { name: "Preview" })).toBeNull();
  });

  it("a managed fund is checked on each NAV: no weekly choice, and it says what it offers", async () => {
    m.investment.mockResolvedValue({ id: "inv-1", fs_name: "Harbour NZ Index Shares Fund", type: "FUND", currency: "NZD", venue_mic: null,
      approved_status: "approved", identifiers: [{ scheme: "TICKER", value: "HNZI", exchange: null, valid_to: null }], issues: [] });
    m.createAlert.mockResolvedValue({ id: 9 });
    const user = userEvent.setup();
    mount();
    expect(await screen.findByText("HNZI")).toBeTruthy();
    expect(screen.queryByLabelText("Check on")).toBeNull();
    expect(screen.getByText(/checked each time a new unit price \(NAV\) is imported/)).toBeTruthy();
    await user.type(screen.getByLabelText("Level"), "1");
    await user.click(screen.getByRole("button", { name: "Create alert" }));
    await waitFor(() => expect(m.createAlert).toHaveBeenCalledWith(expect.objectContaining({ timeframe: "D" })));
  });

  it("an FX pair is checked on its daily rate with no weekly choice", async () => {
    m.investment.mockResolvedValue({ id: "inv-1", fs_name: "NZD/USD", type: "FX", currency: "USD", venue_mic: null, approved_status: "approved",
      identifiers: [{ scheme: "TICKER", value: "NZDUSD", exchange: null, valid_to: null }], issues: [] });
    mount();
    expect(await screen.findByText("NZDUSD")).toBeTruthy();
    expect(screen.queryByLabelText("Check on")).toBeNull();
    expect(screen.getByText(/checked on its daily rate/)).toBeTruthy();
  });

  it("clears an old preview when the rule is edited, so it never describes a different rule", async () => {
    m.previewAlert.mockResolvedValue(preview());
    const user = userEvent.setup();
    mount();
    await user.type(await screen.findByLabelText("Level"), "30");
    await user.click(screen.getByRole("button", { name: /Test against/ }));
    await screen.findByRole("status", { name: "Preview" });
    await user.type(screen.getByLabelText("Level"), "5");
    expect(screen.queryByRole("status", { name: "Preview" })).toBeNull();
  });

  it("warns clearly before allowing alerts on stale data", async () => {
    m.createAlert.mockResolvedValue({ id: 1 });
    const user = userEvent.setup();
    mount();
    await user.type(await screen.findByLabelText("Level"), "30");
    expect(screen.queryByRole("note")).toBeNull();
    await user.click(screen.getByLabelText(/Still alert when the data is stale/));
    expect(screen.getByRole("note").textContent).toContain("removes that protection");
    await user.click(screen.getByRole("button", { name: "Create alert" }));
    await waitFor(() => expect(m.createAlert).toHaveBeenCalledWith(expect.objectContaining({ allow_stale: true })));
  });

  it("hides the 'every day' option for crossover templates and shows the right fields", async () => {
    const user = userEvent.setup();
    mount();
    expect(await screen.findByText(/Every day while it stays there/)).toBeTruthy();
    await user.selectOptions(screen.getByLabelText("Alert type"), "ma_cross");
    expect(screen.queryByText(/Every day while it stays there/)).toBeNull();
    expect(screen.getByLabelText("Fast period")).toBeTruthy();
    expect(screen.getByLabelText("Slow period")).toBeTruthy();
    expect(screen.getByText("SMA(50) crosses above SMA(200)")).toBeTruthy();
  });

  it("surfaces a server rejection without closing", async () => {
    m.createAlert.mockRejectedValue(new Error("alerts need daily price bars"));
    const user = userEvent.setup();
    mount();
    await user.type(await screen.findByLabelText("Level"), "30");
    await user.click(screen.getByRole("button", { name: "Create alert" }));
    await waitFor(() => expect(m.createAlert).toHaveBeenCalled());
    expect(screen.getByRole("dialog", { name: "New alert" })).toBeTruthy();
  });
});

describe("AlertsPanel", () => {
  const mount = () => render(<WorkspaceProvider><Opener><AlertsPanel /></Opener></WorkspaceProvider>);

  it("lists events with the bar date and the source timestamp, and acknowledges one", async () => {
    m.alertEvents.mockResolvedValue({ unacknowledged: 2, events: [ev(2), ev(1, { bar_timestamp: "2026-11-30" })] });
    m.ackAlertEvent.mockResolvedValue({ id: 2 });
    const user = userEvent.setup();
    mount();
    await user.click(screen.getByText("open-panel"));
    const items = await screen.findAllByTestId("alert-event");
    expect(items).toHaveLength(2);
    expect(items[0].textContent).toContain("FPH: Close 3.15 is above 0.01");
    expect(items[0].textContent).toMatch(/Bar .*2026/);
    expect(items[0].textContent).toContain("source as of");
    expect(screen.getByRole("tab", { name: /Events \(2\)/ })).toBeTruthy();
    await user.click(within(items[0]).getByRole("button", { name: "Acknowledge" }));
    await waitFor(() => expect(m.ackAlertEvent).toHaveBeenCalledWith(2));
  });

  it("acknowledges everything and can show acknowledged events", async () => {
    m.alertEvents.mockResolvedValue({ unacknowledged: 1, events: [ev(1)] });
    m.ackAllAlertEvents.mockResolvedValue({ acknowledged: 1 });
    const user = userEvent.setup();
    mount();
    await user.click(screen.getByText("open-panel"));
    await screen.findAllByTestId("alert-event");
    await user.click(screen.getByRole("button", { name: "Acknowledge all" }));
    await waitFor(() => expect(m.ackAllAlertEvents).toHaveBeenCalled());
    await user.click(screen.getByLabelText(/Show acknowledged/));
    await waitFor(() => expect(m.alertEvents).toHaveBeenCalledWith(false));
  });

  it("explains an empty state", async () => {
    const user = userEvent.setup();
    mount();
    await user.click(screen.getByText("open-panel"));
    expect(await screen.findByText("No unacknowledged alerts.")).toBeTruthy();
    await user.click(screen.getByRole("tab", { name: /Rules/ }));
    expect(await screen.findByText(/No alerts yet/)).toBeTruthy();
  });

  it("shows why a rule is silent, switches rules off and on, and deletes after confirmation", async () => {
    m.alerts.mockResolvedValue([
      rule(1),
      rule(2, { status: "skipped_stale", status_label: "Paused: data is stale", status_detail: "latest bar 2026-11-30 is 2 session(s) behind 2026-12-02", ticker: "CBA" }),
      rule(3, { enabled: false, status: "disabled", status_label: "Switched off" }),
      rule(4, { allow_stale: true }),
    ]);
    m.updateAlert.mockResolvedValue({ id: 1 });
    m.deleteAlert.mockResolvedValue(undefined);
    vi.spyOn(window, "confirm").mockReturnValue(true);
    const user = userEvent.setup();
    mount();
    await user.click(screen.getByText("open-panel"));
    await user.click(screen.getByRole("tab", { name: /Rules/ }));
    const rows = await screen.findAllByTestId("alert-rule");
    expect(rows).toHaveLength(4);
    expect(within(rows[1]).getAllByText(/Paused: data is stale/).length).toBeGreaterThan(0);
    expect(rows[1].textContent).toContain("2 session(s) behind");
    expect(within(rows[3]).getByText("Alerts on stale data")).toBeTruthy();
    expect(within(rows[2]).getByRole("button", { name: "Switch on" })).toBeTruthy();
    await user.click(within(rows[0]).getByRole("button", { name: "Switch off" }));
    await waitFor(() => expect(m.updateAlert).toHaveBeenCalledWith(1, { enabled: false }));
    await user.click(within(rows[0]).getByRole("button", { name: /Delete alert/ }));
    await waitFor(() => expect(m.deleteAlert).toHaveBeenCalledWith(1));
  });

  it("does not delete when the confirmation is declined", async () => {
    m.alerts.mockResolvedValue([rule(1)]);
    vi.spyOn(window, "confirm").mockReturnValue(false);
    const user = userEvent.setup();
    mount();
    await user.click(screen.getByText("open-panel"));
    await user.click(screen.getByRole("tab", { name: /Rules/ }));
    await user.click(await screen.findByRole("button", { name: /Delete alert/ }));
    expect(m.deleteAlert).not.toHaveBeenCalled();
  });

  it("Check now reports what fired and how many rules are paused", async () => {
    m.evaluateAlerts.mockResolvedValue({ rules_checked: 3, events_fired: 1, statuses: { ok: 2, skipped_stale: 1 }, skipped_bars: {} });
    const user = userEvent.setup();
    render(<WorkspaceProvider><Opener><AlertsPanel /><Toasts /></Opener></WorkspaceProvider>);
    await user.click(screen.getByText("open-panel"));
    await user.click(await screen.findByRole("button", { name: "Check now" }));
    await waitFor(() => expect(m.evaluateAlerts).toHaveBeenCalled());
    expect(await screen.findByText("Checked 3 alerts: 1 new, 1 paused (stale or missing data)")).toBeTruthy();
  });
});

describe("AlertsBell", () => {
  it("shows no badge when nothing is unread and the count when there is", async () => {
    render(<WorkspaceProvider><AlertsBell /></WorkspaceProvider>);
    expect((await screen.findByTestId("alerts-bell")).getAttribute("aria-label")).toBe("Alerts");
    expect(screen.queryByTestId("alerts-count")).toBeNull();
    cleanup();
    m.alertEvents.mockResolvedValue({ unacknowledged: 3, events: [ev(1), ev(2), ev(3)] });
    render(<WorkspaceProvider><AlertsBell /></WorkspaceProvider>);
    expect((await screen.findByTestId("alerts-count")).textContent).toBe("3");
    expect(screen.getByTestId("alerts-bell").getAttribute("aria-label")).toBe("Alerts, 3 unread");
  });

  it("caps the badge at 99+", async () => {
    m.alertEvents.mockResolvedValue({ unacknowledged: 150, events: [] });
    render(<WorkspaceProvider><AlertsBell /></WorkspaceProvider>);
    expect((await screen.findByTestId("alerts-count")).textContent).toBe("99+");
  });

  it("does not toast alerts that already existed when the app opened", async () => {
    m.alertEvents.mockResolvedValue({ unacknowledged: 2, events: [ev(1), ev(2)] });
    render(<WorkspaceProvider><AlertsBell /><Toasts /></WorkspaceProvider>);
    await screen.findByTestId("alerts-count");
    expect(screen.queryByText(/^Alert:/)).toBeNull();
  });
});

function Toasts() {
  const { toasts } = useUi();
  return <div>{toasts.map((t) => <p key={t.id}>{t.message}</p>)}</div>;
}
