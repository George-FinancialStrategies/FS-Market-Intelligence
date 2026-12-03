import type {
  AlertTimeframe,
  NotificationPrefs,
  ApprovalChangeResult,
  ApprovalList,
  ApprovalStatus,
  AlertCondition,
  FundCadence,
  FundImportReport,
  FundsResponse,
  MasterImportReport,
  ReviewDecision,
  ReviewQueueResponse,
  WatchlistImportOptions,
  WatchlistImportReport,
  AlertEventsResponse,
  AlertPreview,
  AlertRule,
  AlertRuleInput,
  AlertSummary,
  BarsResponse,
  CompareRequest,
  CompareResponse,
  Health,
  IndicatorsResponse,
  InvestmentDetail,
  LayoutInput,
  LayoutMeta,
  SavedLayout,
  SearchHit,
  Timeframe,
  Watchlist,
  WatchlistMeta,
} from "./types";

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

type Params = Record<string, string | number | boolean | undefined | string[]>;

export function buildQuery(params: Params = {}): string {
  const q = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v === undefined) continue;
    if (Array.isArray(v)) v.forEach((x) => q.append(k, x));
    else q.append(k, String(v));
  }
  const s = q.toString();
  return s ? `?${s}` : "";
}

async function request<T>(method: string, path: string, params?: Params, body?: unknown, signal?: AbortSignal, form?: FormData): Promise<T> {
  const res = await fetch(`/api${path}${buildQuery(params)}`, {
    method,
    signal,
    // multipart uploads: let the browser set the boundary header itself
    headers: body === undefined || form ? undefined : { "Content-Type": "application/json" },
    body: form ?? (body === undefined ? undefined : JSON.stringify(body)),
  });
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const j = await res.json();
      detail = typeof j.detail === "string" ? j.detail : JSON.stringify(j.detail ?? j);
    } catch {
      /* non-JSON error body */
    }
    throw new ApiError(res.status, detail);
  }
  return res.status === 204 ? (undefined as T) : ((await res.json()) as T);
}

export const api = {
  health: () => request<Health>("GET", "/health"),
  search: (q: string, signal?: AbortSignal) => request<SearchHit[]>("GET", "/search", { q, limit: 20 }, undefined, signal),
  investment: (id: string) => request<InvestmentDetail>("GET", `/investments/${id}`),
  bars: (id: string, interval: Timeframe, start: string, signal?: AbortSignal) =>
    request<BarsResponse>("GET", `/investments/${id}/bars`, { interval, start }, undefined, signal),
  indicators: (id: string, interval: Timeframe, specs: string[], start: string, signal?: AbortSignal) =>
    request<IndicatorsResponse>(
      "GET",
      `/investments/${id}/indicators`,
      // bars were just fetched, so do not trigger a second provider fetch
      { interval, start, refresh: false, ind: specs.length ? specs : ["sma:20"] },
      undefined,
      signal,
    ),
  watchlists: () => request<WatchlistMeta[]>("GET", "/watchlists"),
  watchlist: (id: number) => request<Watchlist>("GET", `/watchlists/${id}`),
  createWatchlist: (name: string, kind: "personal" | "approved_group" = "personal") =>
    request<{ id: number }>("POST", "/watchlists", undefined, { name, kind }),
  renameWatchlist: (id: number, name: string) => request<{ ok: boolean }>("PUT", `/watchlists/${id}`, undefined, { name }),
  deleteWatchlist: (id: number) => request<void>("DELETE", `/watchlists/${id}`),
  addItem: (id: number, investmentId: string) =>
    request<{ added: boolean }>("POST", `/watchlists/${id}/items`, undefined, { investment_id: investmentId }),
  removeItem: (id: number, investmentId: string) => request<void>("DELETE", `/watchlists/${id}/items/${investmentId}`),
  compare: (body: CompareRequest, signal?: AbortSignal) =>
    request<CompareResponse>("POST", "/compare", undefined, body, signal),
  alerts: () => request<AlertRule[]>("GET", "/alerts"),
  createAlert: (r: AlertRuleInput) => request<{ id: number }>("POST", "/alerts", undefined, r),
  updateAlert: (id: number, patch: { enabled?: boolean; allow_stale?: boolean; name?: string; condition?: AlertCondition }) =>
    request<{ id: number }>("PUT", `/alerts/${id}`, undefined, patch),
  deleteAlert: (id: number) => request<void>("DELETE", `/alerts/${id}`),
  alertNotifications: () => request<NotificationPrefs>("GET", "/alerts/notifications"),
  setAlertNotifications: (email: string, emailEnabled: boolean) =>
    request<NotificationPrefs>("PUT", "/alerts/notifications", undefined, { email: email.trim() || null, email_enabled: emailEnabled }),
  testAlertEmail: () => request<{ sent: boolean }>("POST", "/alerts/notifications/test"),
  alertEvents: (unacknowledged: boolean, signal?: AbortSignal) =>
    request<AlertEventsResponse>("GET", "/alerts/events", { unacknowledged, limit: 100 }, undefined, signal),
  ackAlertEvent: (id: number) => request<{ id: number }>("POST", `/alerts/events/${id}/ack`),
  ackAllAlertEvents: () => request<{ acknowledged: number }>("POST", "/alerts/events/ack-all"),
  evaluateAlerts: () => request<AlertSummary>("POST", "/alerts/evaluate"),
  previewAlert: (investmentId: string, condition: AlertCondition, timeframe: AlertTimeframe = "D", signal?: AbortSignal) =>
    request<AlertPreview>("POST", "/alerts/preview", undefined, { investment_id: investmentId, condition, bars: 60, timeframe }, signal),
  importMaster: (file: File, dryRun: boolean) => {
    const f = new FormData();
    f.append("file", file);
    f.append("dry_run", String(dryRun));
    return request<MasterImportReport>("POST", "/investments/import", undefined, undefined, undefined, f);
  },
  importWatchlist: (file: File, o: WatchlistImportOptions) => {
    const f = new FormData();
    f.append("file", file);
    if (o.watchlistId != null) f.append("watchlist_id", String(o.watchlistId));
    if (o.newName) f.append("new_name", o.newName);
    f.append("mode", o.mode);
    f.append("dry_run", String(o.dryRun));
    f.append("split_sections", String(o.splitSections));
    return request<WatchlistImportReport>("POST", "/watchlists/import", undefined, undefined, undefined, f);
  },
  reviewQueue: () => request<ReviewQueueResponse>("GET", "/review-queue"),
  resolveReview: (id: number, decision: ReviewDecision) =>
    request<{ id: number; decision: string; investment_id: string | null }>("POST", `/review-queue/${id}/resolve`, undefined, { decision }),
  approvals: (status: ApprovalStatus | "", q: string) =>
    request<ApprovalList>("GET", "/approvals", { status: status || undefined, q: q.trim() || undefined }),
  changeApproval: (id: string, change: { status?: ApprovalStatus; active?: boolean }) =>
    request<ApprovalChangeResult>("POST", `/approvals/${id}`, undefined, change),
  funds: () => request<FundsResponse>("GET", "/funds"),
  importFundNavs: (file: File, o: { source: string; document: string; dryRun: boolean }) => {
    const f = new FormData();
    f.append("file", file);
    if (o.source.trim()) f.append("default_source", o.source.trim());
    if (o.document.trim()) f.append("default_document", o.document.trim());
    f.append("dry_run", String(o.dryRun));
    return request<FundImportReport>("POST", "/funds/import", undefined, undefined, undefined, f);
  },
  setFundPolicy: (id: string, cadence: FundCadence, staleAfterDays?: number) =>
    request<{ id: string }>("PUT", `/funds/${id}/policy`, undefined, { expected_cadence: cadence, stale_after_days: staleAfterDays }),
  layouts: () => request<LayoutMeta[]>("GET", "/layouts"),
  layout: (id: number) => request<SavedLayout>("GET", `/layouts/${id}`),
  createLayout: (l: LayoutInput) => request<{ id: number }>("POST", "/layouts", undefined, l),
  updateLayout: (id: number, l: LayoutInput) => request<{ id: number }>("PUT", `/layouts/${id}`, undefined, l),
  deleteLayout: (id: number) => request<void>("DELETE", `/layouts/${id}`),
  refreshWatchlist: (id: number) => request<{ refreshed: Record<string, string> }>("POST", `/watchlists/${id}/refresh`),
};
