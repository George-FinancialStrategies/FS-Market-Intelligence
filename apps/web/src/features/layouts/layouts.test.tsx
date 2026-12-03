import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { LayoutMeta, SavedLayout } from "../../api/types";
import { selectedId, useWorkspace, WorkspaceProvider } from "../../state/workspace";
import { LayoutMenu } from "./LayoutMenu";
import { WorkspaceToolbar } from "./WorkspaceToolbar";

vi.mock("../../api/client", () => ({
  api: { layouts: vi.fn(), layout: vi.fn(), createLayout: vi.fn(), updateLayout: vi.fn(), deleteLayout: vi.fn() },
  ApiError: class extends Error {},
}));
import { api } from "../../api/client";
const m = vi.mocked(api);

const meta = (id: number, name: string, n: 1 | 2 | 4 = 2): LayoutMeta => ({
  id, name, panel_count: n, link_symbol: true, link_timeframe: false, link_crosshair: true, updated_at: "x",
});
const full = (l: LayoutMeta): SavedLayout => ({
  ...l,
  panels: [
    { slot: 0, investment_id: "FPH", timeframe: "1d", indicators: ["rsi"], options: { range: "5Y" } },
    { slot: 1, investment_id: null, timeframe: "1w", indicators: [], options: { range: "5Y" } },
  ],
});

function State() {
  const { state } = useWorkspace();
  return (
    <output data-testid="s">
      {JSON.stringify({ n: state.layoutCount, sel: selectedId(state), ref: state.layoutName, range: state.range, links: state.links })}
    </output>
  );
}
const read = () => JSON.parse(screen.getByTestId("s").textContent!);

beforeEach(() => {
  localStorage.clear();
  vi.clearAllMocks();
  m.layouts.mockResolvedValue([meta(1, "Daily + weekly")]);
});
afterEach(cleanup);

describe("WorkspaceToolbar", () => {
  it("switches layout, toggles links and range", async () => {
    const user = userEvent.setup();
    render(<WorkspaceProvider><WorkspaceToolbar /><State /></WorkspaceProvider>);
    expect(read().n).toBe(1);
    await user.click(screen.getByRole("button", { name: "4 charts" }));
    expect(read().n).toBe(4);
    expect(screen.getByRole("button", { name: "4 charts" }).getAttribute("aria-pressed")).toBe("true");
    await user.click(screen.getByRole("button", { name: "Timeframe" }));
    expect(read().links.timeframe).toBe(true);
    await user.click(screen.getByRole("button", { name: "Crosshair" }));
    expect(read().links.crosshair).toBe(false);
    await user.click(screen.getByRole("button", { name: "5Y" }));
    expect(read().range).toBe("5Y");
  });
});

describe("LayoutMenu", () => {
  const open = async (user: ReturnType<typeof userEvent.setup>) => {
    await user.click(screen.getByTestId("layouts-button"));
    return screen.findByRole("dialog", { name: "Saved layouts" });
  };

  it("loads a saved layout into the workspace", async () => {
    m.layout.mockResolvedValue(full(meta(1, "Daily + weekly")));
    const user = userEvent.setup();
    render(<WorkspaceProvider><LayoutMenu /><State /></WorkspaceProvider>);
    await open(user);
    await user.click(await screen.findByText("Daily + weekly"));
    await waitFor(() => expect(read()).toMatchObject({ n: 2, sel: "FPH", ref: "Daily + weekly", range: "5Y" }));
    expect(screen.getByTestId("layouts-button").textContent).toContain("Daily + weekly");
  });

  it("saves the current workspace as a new layout and remembers it", async () => {
    m.createLayout.mockResolvedValue({ id: 5 });
    const user = userEvent.setup();
    render(<WorkspaceProvider><LayoutMenu /><State /></WorkspaceProvider>);
    await open(user);
    await user.type(screen.getByLabelText("Layout name"), "My layout{Enter}");
    await waitFor(() => expect(m.createLayout).toHaveBeenCalledTimes(1));
    const sent = m.createLayout.mock.calls[0][0];
    expect(sent).toMatchObject({ name: "My layout", panel_count: 1, link_symbol: true, link_crosshair: true });
    expect(sent.panels).toHaveLength(1);
    await waitFor(() => expect(read().ref).toBe("My layout"));
  });

  it("offers Update for the loaded layout and sends the same name", async () => {
    m.layout.mockResolvedValue(full(meta(1, "Daily + weekly")));
    m.updateLayout.mockResolvedValue({ id: 1 });
    const user = userEvent.setup();
    render(<WorkspaceProvider><LayoutMenu /><State /></WorkspaceProvider>);
    await open(user);
    await user.click(await screen.findByText("Daily + weekly"));
    await user.click(screen.getByTestId("layouts-button"));
    await user.click(await screen.findByRole("button", { name: /Update/ }));
    await waitFor(() =>
      expect(m.updateLayout).toHaveBeenCalledWith(1, expect.objectContaining({ name: "Daily + weekly", panel_count: 2 })));
  });

  it("rejects an empty name and surfaces server errors without losing state", async () => {
    m.createLayout.mockRejectedValue(new Error("you already have a layout called x"));
    const user = userEvent.setup();
    render(<WorkspaceProvider><LayoutMenu /><State /></WorkspaceProvider>);
    await open(user);
    await user.click(screen.getByRole("button", { name: "Save" }));
    expect(m.createLayout).not.toHaveBeenCalled();
    await user.type(screen.getByLabelText("Layout name"), "x{Enter}");
    await waitFor(() => expect(m.createLayout).toHaveBeenCalled());
    expect(read().ref).toBeNull();
  });

  it("deletes after confirmation and forgets the reference if it was loaded", async () => {
    m.layout.mockResolvedValue(full(meta(1, "Daily + weekly")));
    m.deleteLayout.mockResolvedValue(undefined);
    vi.spyOn(window, "confirm").mockReturnValue(true);
    const user = userEvent.setup();
    render(<WorkspaceProvider><LayoutMenu /><State /></WorkspaceProvider>);
    await open(user);
    await user.click(await screen.findByText("Daily + weekly"));
    await user.click(screen.getByTestId("layouts-button"));
    await user.click(await screen.findByLabelText("Delete layout Daily + weekly"));
    await waitFor(() => expect(m.deleteLayout).toHaveBeenCalledWith(1));
    await waitFor(() => expect(read().ref).toBeNull());
  });

  it("does not delete when the confirmation is declined", async () => {
    vi.spyOn(window, "confirm").mockReturnValue(false);
    const user = userEvent.setup();
    render(<WorkspaceProvider><LayoutMenu /></WorkspaceProvider>);
    await open(user);
    await user.click(await screen.findByLabelText("Delete layout Daily + weekly"));
    expect(m.deleteLayout).not.toHaveBeenCalled();
  });
});
