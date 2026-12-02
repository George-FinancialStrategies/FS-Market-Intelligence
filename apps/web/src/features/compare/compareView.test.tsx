import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { TradingViewLink } from "../../components/TradingViewLink";
import { INITIAL, type Workspace } from "../../state/model";
import { useUi, WorkspaceProvider } from "../../state/workspace";
import { CompareTable } from "./CompareTable";
import CompareView from "./CompareView";
import { response, row } from "./testData";

vi.mock("../../api/client", () => ({ api: { compare: vi.fn() }, ApiError: class extends Error {} }));
vi.mock("./CompareChart", () => ({
  default: ({ data }: { data: { series: unknown[] } }) => <div data-testid="chart-stub">{data.series.length} series</div>,
}));
import { api } from "../../api/client";
const compare = vi.mocked(api.compare);

const withCompare = (over: Partial<Workspace["compare"]> = {}): Workspace => ({
  ...INITIAL, view: "compare", compare: { ids: ["a", "b"], basis: "total", currency: "local", ...over },
});

beforeEach(() => { localStorage.clear(); vi.clearAllMocks(); compare.mockResolvedValue(response()); });
afterEach(cleanup);

describe("CompareTable", () => {
  it("shows returns, risk, a dash for missing annualised, drawdown dates and one row per investment", () => {
    render(<CompareTable data={response()} />);
    const fph = screen.getByTestId("compare-row-FPH");
    expect(within(fph).getByText("+10.00%")).toBeTruthy();
    expect(fph.querySelector("[data-col=annualised_return]")!.textContent).toBe("–");
    expect(fph.querySelector("[data-col=annualised_return]")!.getAttribute("title")).toContain("under one year");
    expect(fph.querySelector("[data-col=volatility]")!.textContent).toBe("22.0%");
    expect(fph.querySelector("[data-col=max_drawdown]")!.getAttribute("title")).toMatch(/Peak .* trough/);
    expect(screen.getAllByRole("row")).toHaveLength(3);          // header + 2
  });

  it("puts data-quality badges on every row, including provenance for funds", () => {
    render(<CompareTable data={response()} />);
    for (const t of ["FPH", "HNZI"]) {
      const r = screen.getByTestId(`compare-row-${t}`);
      expect(within(r).getByTestId("badge-freshness")).toBeTruthy();
      expect(within(r).getByTestId("badge-licence")).toBeTruthy();
      expect(within(r).getByTestId("badge-updated")).toBeTruthy();
    }
    expect(within(screen.getByTestId("compare-row-HNZI")).getByText("Manual import")).toBeTruthy();
    expect(within(screen.getByTestId("compare-row-HNZI")).getByText("Fund NAV")).toBeTruthy();
  });

  it("links to TradingView only where TradingView can show the instrument", () => {
    render(<CompareTable data={response()} />);
    const link = within(screen.getByTestId("compare-row-FPH")).getByTestId("tv-link");
    expect(link.getAttribute("href")).toBe("https://www.tradingview.com/chart/?symbol=NZX%3AFPH");
    expect(link.getAttribute("target")).toBe("_blank");
    expect(link.getAttribute("rel")).toContain("noopener");
    expect(within(screen.getByTestId("compare-row-HNZI")).queryByTestId("tv-link")).toBeNull();     // a managed fund
  });

  it("sorts when a header is clicked and reverses on a second click", async () => {
    const data = response({ table: [row({ ticker: "AAA", total_return: 0.01 }), row({ investment_id: "b", ticker: "BBB", total_return: 0.5 })],
      series: response().series, meta: response().meta });
    const user = userEvent.setup();
    render(<CompareTable data={data} />);
    const order = () => screen.getAllByTestId(/compare-row-/).map((r) => r.getAttribute("data-testid")!.replace("compare-row-", ""));
    expect(order()).toEqual(["BBB", "AAA"]);                       // default: best total return first
    await user.click(screen.getByRole("button", { name: /Total return/ }));
    expect(order()).toEqual(["AAA", "BBB"]);
    await user.click(screen.getByRole("button", { name: /Investment/ }));
    expect(order()).toEqual(["AAA", "BBB"]);
    expect(screen.getByRole("columnheader", { name: /Investment/ }).getAttribute("aria-sort")).toBe("ascending");
  });

  it("marks which return is charted", () => {
    render(<CompareTable data={response({ basis: "price" })} />);
    expect(screen.getByRole("button", { name: /Price return ●/ })).toBeTruthy();
    expect(screen.queryByRole("button", { name: /Total return ●/ })).toBeNull();
  });

  it("shows NZD instead of the local currency when converted", () => {
    render(<CompareTable data={response({ currency: "NZD" })} />);
    expect(within(screen.getByTestId("compare-row-FPH")).getByText("NZD")).toBeTruthy();
  });
});

describe("CompareView", () => {
  it("requests the comparison with the chosen options and renders chart, table and window", async () => {
    render(<WorkspaceProvider initial={withCompare()}><CompareView /></WorkspaceProvider>);
    expect(await screen.findByTestId("chart-stub")).toBeTruthy();
    expect(screen.getByTestId("compare-table")).toBeTruthy();
    const body = compare.mock.calls[0][0];
    expect(body).toMatchObject({ investment_ids: ["a", "b"], basis: "total", currency: "local" });
    expect(body.start < body.end).toBe(true);
    expect(screen.getByText(/Indexed to 100 on/)).toBeTruthy();
  });

  it("re-requests when basis or currency changes", async () => {
    const user = userEvent.setup();
    render(<WorkspaceProvider initial={withCompare()}><CompareView /></WorkspaceProvider>);
    await screen.findByTestId("chart-stub");
    await user.click(screen.getByRole("button", { name: "NZD" }));
    await waitFor(() => expect(compare).toHaveBeenLastCalledWith(expect.objectContaining({ currency: "NZD" }), expect.anything()));
    await user.click(within(screen.getByRole("group", { name: "Basis" })).getByRole("button", { name: "Price return" }));
    await waitFor(() => expect(compare).toHaveBeenLastCalledWith(expect.objectContaining({ basis: "price", currency: "NZD" }), expect.anything()));
  });

  it("removes an investment and shows warnings from the server", async () => {
    compare.mockResolvedValue(response({ warnings: ["Window ends 2026-11-20 because HNZI has no later observation"] }));
    const user = userEvent.setup();
    render(<WorkspaceProvider initial={withCompare()}><CompareView /></WorkspaceProvider>);
    expect((await screen.findByRole("status", { name: "Comparison warnings" })).textContent).toContain("Window ends");
    await user.click(screen.getByRole("button", { name: "Remove HNZI from comparison" }));
    await waitFor(() => expect(compare).toHaveBeenLastCalledWith(expect.objectContaining({ investment_ids: ["a"] }), expect.anything()));
  });

  it("explains an empty comparison without calling the server", () => {
    render(<WorkspaceProvider initial={withCompare({ ids: [] })}><CompareView /></WorkspaceProvider>);
    expect(screen.getByText(/No investments chosen/)).toBeTruthy();
    expect(compare).not.toHaveBeenCalled();
  });

  it("surfaces a server error (for example missing FX) with a retry", async () => {
    compare.mockRejectedValueOnce(new Error("no NZD/USD FX data stored: add the pair to the investment master and refresh"));
    const user = userEvent.setup();
    render(<WorkspaceProvider initial={withCompare({ currency: "NZD" })}><CompareView /></WorkspaceProvider>);
    expect((await screen.findByRole("alert")).textContent).toContain("NZD/USD");
    await user.click(screen.getByRole("button", { name: "Retry" }));
    expect(await screen.findByTestId("chart-stub")).toBeTruthy();
  });

  it("opens the search palette from Add investment", async () => {
    function Probe() { return <output data-testid="p">{String(useUi().paletteOpen)}</output>; }
    const user = userEvent.setup();
    render(<WorkspaceProvider initial={withCompare()}><CompareView /><Probe /></WorkspaceProvider>);
    await screen.findByTestId("chart-stub");
    await user.click(screen.getByRole("button", { name: /Add investment/ }));
    expect(screen.getByTestId("p").textContent).toBe("true");
  });

  it("lists data sources and reconciliation details", async () => {
    render(<WorkspaceProvider initial={withCompare()}><CompareView /></WorkspaceProvider>);
    await screen.findByTestId("chart-stub");
    expect(screen.getByText(/Data sources & reconciliation/)).toBeTruthy();
    expect(screen.getByText(/never filled in/)).toBeTruthy();
  });
});

describe("TradingViewLink", () => {
  it("renders an external link that cannot reach back into the app", () => {
    render(<TradingViewLink url="https://www.tradingview.com/chart/?symbol=ASX%3ACBA" ticker="CBA" />);
    const a = screen.getByRole("link", { name: "Open CBA in TradingView" });
    expect(a.getAttribute("href")).toContain("ASX%3ACBA");
    expect(a.getAttribute("rel")).toBe("noopener noreferrer");
  });
  it("renders nothing without a URL", () => {
    const { container } = render(<TradingViewLink url={null} ticker="HNZI" />);
    expect(container.innerHTML).toBe("");
  });
  it("does not trigger the row click it sits inside", async () => {
    const onRow = vi.fn();
    const user = userEvent.setup();
    render(<div onClick={onRow}><TradingViewLink url="https://www.tradingview.com/chart/?symbol=NZX%3AFPH" ticker="FPH" icon /></div>);
    const a = screen.getByTestId("tv-link");
    a.addEventListener("click", (e) => e.preventDefault());       // jsdom cannot navigate
    await user.click(a);
    expect(onRow).not.toHaveBeenCalled();
  });
});
