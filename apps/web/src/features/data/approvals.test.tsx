import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { ApprovalItem, ApprovalList } from "../../api/types";
import { WorkspaceProvider } from "../../state/workspace";
import { Approvals } from "./Approvals";

vi.mock("../../api/client", () => ({ api: { approvals: vi.fn(), changeApproval: vi.fn() }, ApiError: class extends Error {} }));
import { api } from "../../api/client";
const m = vi.mocked(api);

const item = (over: Partial<ApprovalItem> = {}): ApprovalItem => ({
  id: "i1", fs_name: "Newco Holdings", type: "SHARE", currency: "NZD", venue_mic: "XNZE", manager: null,
  approved_status: "pending", active: 1, ticker: "NEWC", isin: null, created_at: "2026-12-01T00:00:00Z", ...over,
});
const list = (items: ApprovalItem[], canEdit = true): ApprovalList => ({
  can_edit: canEdit, items, truncated: false, counts: { approved: 4, pending: items.length, rejected: 1 },
});
const mount = () => render(<WorkspaceProvider><Approvals /></WorkspaceProvider>);

beforeEach(() => { localStorage.clear(); vi.clearAllMocks(); m.approvals.mockResolvedValue(list([item()])); });
afterEach(cleanup);

describe("Approvals", () => {
  it("starts on the pending filter and shows the pending count", async () => {
    mount();
    expect(await screen.findByText("Newco Holdings")).toBeTruthy();
    expect(m.approvals).toHaveBeenCalledWith("pending", "");
    expect(screen.getByText("1 pending")).toBeTruthy();
  });

  it("approves a pending investment and reloads", async () => {
    m.changeApproval.mockResolvedValue({ id: "i1", approved_status: "approved", active: true, changed: true });
    mount();
    await userEvent.click(await screen.findByRole("button", { name: "Approve" }));
    expect(m.changeApproval).toHaveBeenCalledWith("i1", { status: "approved" });
    await waitFor(() => expect(m.approvals).toHaveBeenCalledTimes(2));
  });

  it("offers only the actions that make sense for the current state", async () => {
    m.approvals.mockResolvedValue(list([item({ approved_status: "rejected", active: 0 })]));
    mount();
    expect(await screen.findByRole("button", { name: "Back to pending" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Approve" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Reject" })).toBeNull();
    expect(screen.getByRole("button", { name: "Reactivate" })).toBeTruthy();
    expect(screen.getByText("inactive")).toBeTruthy();
  });

  it("deactivates an approved investment", async () => {
    m.approvals.mockResolvedValue(list([item({ approved_status: "approved" })]));
    m.changeApproval.mockResolvedValue({ id: "i1", approved_status: "approved", active: false, changed: true });
    mount();
    await userEvent.click(await screen.findByRole("button", { name: "Deactivate" }));
    expect(m.changeApproval).toHaveBeenCalledWith("i1", { active: false });
  });

  it("disables every action for people who are not approval editors", async () => {
    m.approvals.mockResolvedValue(list([item()], false));
    mount();
    expect(await screen.findByText(/Only an approval editor can change these/)).toBeTruthy();
    for (const name of ["Approve", "Reject", "Deactivate"]) expect(screen.getByRole("button", { name })).toHaveProperty("disabled", true);
  });

  it("searches after a short pause and does not treat a refused change as success", async () => {
    m.changeApproval.mockRejectedValue(new Error("only an approval editor may approve"));
    mount();
    await screen.findByText("Newco Holdings");
    await userEvent.type(screen.getByLabelText("Find investment"), "new");
    await waitFor(() => expect(m.approvals).toHaveBeenLastCalledWith("pending", "new"));
    const loads = m.approvals.mock.calls.length;
    await userEvent.click(screen.getByRole("button", { name: "Approve" }));
    await waitFor(() => expect(m.changeApproval).toHaveBeenCalledWith("i1", { status: "approved" }));
    // a refused change must not look like a success: no reload, and the button is usable again
    await waitFor(() => expect(screen.getByRole("button", { name: "Approve" })).toHaveProperty("disabled", false));
    expect(m.approvals.mock.calls.length).toBe(loads);
  });
});
