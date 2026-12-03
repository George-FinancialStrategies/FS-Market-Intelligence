export type Timeframe = "1d" | "1w" | "1mo";
export type RangeKey = "1M" | "3M" | "6M" | "1Y" | "5Y" | "MAX";

export interface Health {
  status: string;
  provider: string;
  licence_class: string;
  is_fixture: boolean;
}

export interface SearchHit {
  id: string;
  name: string;
  ticker: string | null;
  type: "SHARE" | "ETF" | "FUND" | "INDEX" | "FX";
  venue_mic: string | null;
  currency: string;
  approved_status: "approved" | "pending" | "rejected";
}

export interface WatchlistMeta {
  id: number;
  name: string;
  kind: "personal" | "approved_group";
  item_count: number;
}

export interface FreshnessLite {
  status: "fresh" | "stale" | "no_data";
  is_stale: boolean;
  lag_sessions: number;
  reason: string | null;
}

export interface WatchlistItem {
  investment_id: string;
  ticker: string | null;
  name: string;
  type: SearchHit["type"];
  currency: string;
  venue_mic: string | null;
  approved_status: SearchHit["approved_status"];
  last_close: number | null;
  change_pct: number | null;
  last_date: string | null;
  licence_class: string | null;
  tradingview_url?: string | null;
  freshness: FreshnessLite | null;
}

export interface Watchlist {
  id: number;
  name: string;
  kind: WatchlistMeta["kind"];
  items: WatchlistItem[];
}

export interface Provenance {
  source: string;
  retrieved_at: string;
  source_timestamp: string | null;
  licence_class: string;
  is_adjusted: boolean;
  is_delayed: boolean;
  quality_flags: string[];
}

export interface Freshness {
  status: "fresh" | "stale" | "no_data";
  is_stale: boolean;
  last_bar_date: string | null;
  expected_last_session: string | null;
  lag_sessions: number;
  last_success_at: string | null;
  fetch_failing: boolean;
  backoff_until: string | null;
  reason: string | null;
}

export interface Bar {
  time: string;
  open: number | null;
  high: number | null;
  low: number | null;
  close: number;
  adjusted_close: number | null;
  volume: number | null;
  quality_flags: string[];
}

export interface FetchInfo {
  status: string;
  error: string | null;
  backoff_until: string | null;
}

export interface BarsResponse {
  investment_id: string;
  interval: Timeframe;
  currency: string | null;
  bars: Bar[];
  provenance: Provenance | null;
  freshness: Freshness;
  gaps: string[];
  fetch: FetchInfo | null;
}

export interface IndicatorPoint {
  time: string;
  value: number;
  up?: boolean;
}

export interface IndicatorLine {
  name: string;
  kind: "line" | "histogram";
  points: IndicatorPoint[];
}

export interface IndicatorSeries {
  key: string;
  name: string;
  label: string;
  params: number[];
  pane: "price" | "separate";
  levels: number[] | null;
  warmup_bars: number;
  status: "ok" | "unavailable";
  note: string | null;
  cached: boolean;
  lines: IndicatorLine[];
}

export interface IndicatorsResponse {
  investment_id: string;
  interval: Timeframe;
  engine: string;
  bars: number;
  last_bar: string | null;
  gaps: number;
  partial_last_bar: boolean;
  warnings: string[];
  indicators: IndicatorSeries[];
}

export interface InvestmentDetail {
  id: string;
  fs_name: string;
  type: SearchHit["type"];
  currency: string;
  venue_mic: string | null;
  approved_status: SearchHit["approved_status"];
  identifiers: { scheme: string; value: string; exchange: string | null; valid_to: string | null }[];
  issues: { kind: string; severity: string; detail: string }[];
  tradingview_url?: string | null;
}

export type LayoutCount = 1 | 2 | 4;

export interface LayoutMeta {
  id: number;
  name: string;
  panel_count: LayoutCount;
  link_symbol: boolean;
  link_timeframe: boolean;
  link_crosshair: boolean;
  updated_at: string;
}

export interface LayoutPanel {
  slot: number;
  investment_id: string | null;
  timeframe: Timeframe;
  indicators: string[];
  options: { range?: RangeKey };
}

export interface SavedLayout extends LayoutMeta {
  panels: LayoutPanel[];
}

export type LayoutInput = Omit<SavedLayout, "id" | "updated_at">;

export type Basis = "total" | "price";
export type CurrencyView = "local" | "NZD";

export interface CompareRow {
  investment_id: string;
  name: string;
  ticker: string | null;
  type: SearchHit["type"];
  tradingview_url: string | null;
  local_currency: string;
  base_date: string | null;
  end_date: string | null;
  observations: number;
  price_return: number | null;
  total_return: number | null;
  annualised_return: number | null;
  volatility: number | null;
  max_drawdown: number | null;
  drawdown_peak: string | null;
  drawdown_trough: string | null;
  flags: string[];
}

export interface CompareMeta {
  investment_id: string;
  type: SearchHit["type"];
  provenance: (Partial<Provenance> & { source: string; retrieved_at: string; licence_class: string; source_document?: string }) | null;
  freshness: { status: "fresh" | "stale" | "no_data"; is_stale: boolean; last_bar_date: string | null; lag_sessions: number | null; reason: string | null } | null;
  fx: string | null;
}

export interface CompareResponse {
  currency: CurrencyView;
  basis: Basis;
  window: { base_date: string; end_date: string; requested_start: string; requested_end: string };
  dates: string[];
  series: { investment_id: string; name: string; ticker: string | null; values: (number | null)[]; gap_dates: string[] }[];
  table: CompareRow[];
  meta: CompareMeta[];
  warnings: string[];
}

export interface CompareRequest {
  investment_ids: string[];
  start: string;
  end: string;
  basis: Basis;
  currency: CurrencyView;
}

export type AlertOp = "is_above" | "is_below" | "crosses_above" | "crosses_below";
export interface AlertSeriesRef { series: string; params?: number[] }
export interface AlertCondition {
  left: AlertSeriesRef;
  op: AlertOp;
  right: { value: number } | AlertSeriesRef;
}

export type AlertStatus = "waiting" | "ok" | "skipped_stale" | "skipped_no_data" | "disabled" | "error";

export type AlertTimeframe = "D" | "W";

export interface AlertRule {
  id: number;
  investment_id: string;
  ticker: string;
  investment_name: string;
  name: string;
  description: string;
  kind: "price" | "indicator";
  condition: AlertCondition | null;
  timeframe: AlertTimeframe;
  enabled: boolean;
  allow_stale: boolean;
  status: AlertStatus;
  status_label: string;
  status_detail: string | null;
  armed_from: string | null;
  last_evaluated_bar: string | null;
  last_checked_at: string | null;
  last_event: { bar_timestamp: string; fired_at: string; message: string } | null;
}

export interface AlertEvent {
  id: number;
  rule_id: number;
  rule_name: string;
  investment_id: string;
  ticker: string;
  bar_timestamp: string;
  source_timestamp: string | null;
  value: number | null;
  message: string;
  fired_at: string;
  acknowledged_at: string | null;
}

export interface AlertEventsResponse { unacknowledged: number; events: AlertEvent[] }

export interface AlertPreview {
  description: string;
  bars_considered: number;
  bars_evaluated: number;
  fires: { bar: string; value: number; right: number; message: string }[];
  skipped: Record<string, number>;
  last_bar: string | null;
  stale: boolean;
  stale_reason: string | null;
}

export interface AlertSummary {
  rules_checked: number;
  events_fired: number;
  statuses: Record<string, number>;
  skipped_bars: Record<string, number>;
}

export interface AlertRuleInput {
  investment_id: string;
  condition: AlertCondition;
  name?: string;
  allow_stale?: boolean;
  enabled?: boolean;
  timeframe?: AlertTimeframe;
}

export type MasterRowStatus = "created" | "matched" | "updated" | "queued" | "error";
export interface MasterRowResult {
  line: number;
  status: MasterRowStatus;
  name: string;
  ticker: string;
  message: string;
  investment_id: string | null;
  review_id: number | null;
}
export interface MasterImportReport {
  dry_run: boolean;
  total: number;
  created: number;
  matched: number;
  updated: number;
  queued: number;
  errors: number;
  can_approve: boolean;
  rows: MasterRowResult[];
}

export type WlRowStatus = "added" | "duplicate" | "unmatched" | "ambiguous" | "rejected";
export interface WlRowResult {
  line: number;
  input: string;
  status: WlRowStatus;
  reason: string;
  investment_id: string | null;
  ticker: string;
  name: string;
  section: string | null;
}
export interface WatchlistImportReport {
  dry_run: boolean;
  format: "tradingview" | "table";
  mode: "append" | "replace";
  total: number;
  added: number;
  duplicates: number;
  unmatched: number;
  ambiguous: number;
  rejected: number;
  lists: { name: string; id: number | null; created: boolean; added: number }[];
  rows: WlRowResult[];
}

export interface ReviewItem {
  id: number;
  source_file: string | null;
  row_number: number | null;
  row: { fs_name: string; type: string; currency: string; ticker: string | null; venue_mic: string | null; isin: string | null; share_class: string | null };
  candidate: { id: string; fs_name: string; type: string; currency: string; venue_mic: string | null; ticker: string | null; isin: string | null; approved_status: string } | null;
  match_score: number | null;
  reason: string;
  status: "open" | "merged" | "created" | "rejected";
}
export interface ReviewQueueResponse { can_resolve: boolean; items: ReviewItem[] }
export type ReviewDecision = "merge" | "create" | "reject";

export interface WatchlistImportOptions {
  watchlistId?: number | null;
  newName?: string;
  mode: "append" | "replace";
  dryRun: boolean;
  splitSections: boolean;
}

export type FundCadence = "daily" | "weekly" | "monthly" | "quarterly";
export interface FundFreshness {
  status: "fresh" | "stale" | "no_data";
  last_valuation_date: string | null;
  age_days: number | null;
  stale_after_days: number;
  cadence: FundCadence;
  is_stale: boolean;
}
export interface FundRow {
  id: string;
  ticker: string | null;
  name: string;
  currency: string;
  manager: string | null;
  approved_status: string;
  nav_count: number;
  last: { valuation_date: string; nav: number; source: string; source_document: string } | null;
  freshness: FundFreshness;
  policy_is_explicit: boolean;
}
export interface FundsResponse {
  can_edit: boolean;
  default_stale_days: Record<FundCadence, number>;
  funds: FundRow[];
}
export interface FundImportReport {
  dry_run: boolean;
  total: number;
  inserted: number;
  updated: number;
  unchanged: number;
  rejected: { line: number; reason: string }[];
}

export type ApprovalStatus = "approved" | "pending" | "rejected";
export interface ApprovalItem {
  id: string; fs_name: string; type: string; currency: string; venue_mic: string | null; manager: string | null;
  approved_status: ApprovalStatus; active: number; ticker: string | null; isin: string | null; created_at: string;
}
export interface ApprovalList {
  can_edit: boolean; items: ApprovalItem[]; truncated: boolean; counts: Record<ApprovalStatus, number>;
}
export interface ApprovalChangeResult { id: string; approved_status: ApprovalStatus; active: boolean; changed: boolean }

export interface NotificationPrefs {
  email_available: boolean; email: string | null; email_enabled: boolean; allowed_domains: string[];
}
