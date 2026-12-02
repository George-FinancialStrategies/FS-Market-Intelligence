import type { CompareMeta, CompareResponse, CompareRow } from "../../api/types";

export const row = (over: Partial<CompareRow> = {}): CompareRow => ({
  investment_id: "a", name: "Fisher & Paykel Healthcare", ticker: "FPH", type: "SHARE",
  tradingview_url: "https://www.tradingview.com/chart/?symbol=NZX%3AFPH",
  local_currency: "NZD", base_date: "2026-01-02", end_date: "2026-11-27", observations: 230, price_return: 0.08, total_return: 0.1,
  annualised_return: null, volatility: 0.22, max_drawdown: -0.15, drawdown_peak: "2026-03-02", drawdown_trough: "2026-06-01",
  flags: ["period_under_1y"], ...over,
});

export const meta = (over: Partial<CompareMeta> = {}): CompareMeta => ({
  investment_id: "a", type: "SHARE",
  provenance: { source: "fixture", retrieved_at: "2026-11-27T10:05:00Z", source_timestamp: "2026-11-27T03:45:00Z", licence_class: "fixture" },
  freshness: { status: "fresh", is_stale: false, last_bar_date: "2026-11-27", lag_sessions: 0, reason: null }, fx: null, ...over,
});

export const response = (over: Partial<CompareResponse> = {}): CompareResponse => ({
  currency: "local", basis: "total",
  window: { base_date: "2026-01-02", end_date: "2026-01-06", requested_start: "2026-01-01", requested_end: "2026-01-06" },
  dates: ["2026-01-02", "2026-01-05", "2026-01-06"],
  series: [
    { investment_id: "a", name: "Fisher & Paykel Healthcare", ticker: "FPH", values: [100, 101, 103], gap_dates: [] },
    { investment_id: "b", name: "Harbour NZ Index", ticker: "HNZI", values: [100, null, 102], gap_dates: [] },
  ],
  table: [
    row(),
    row({ investment_id: "b", name: "Harbour NZ Index", ticker: "HNZI", type: "FUND", tradingview_url: null, total_return: 0.02, price_return: 0.02, flags: ["fund_nav"] }),
  ],
  meta: [
    meta(),
    meta({ investment_id: "b", type: "FUND", provenance: { source: "Harbour", source_document: "units.csv", retrieved_at: "2026-11-27T01:00:00Z", licence_class: "manual_import" } }),
  ],
  warnings: [], ...over,
});
