/** Workspace model: panels, linking rules and (de)serialisation of saved layouts. Pure, no React. */
import type { Basis, CurrencyView, LayoutCount, LayoutInput, RangeKey, SavedLayout, Timeframe } from "../api/types";
import { DEFAULT_INDICATORS, INDICATOR_PRESETS, toggle } from "../lib/indicators";
import { RANGES } from "../lib/ranges";

export interface PanelState {
  investmentId: string | null;
  timeframe: Timeframe;
  indicators: string[];
}

export interface Links {
  symbol: boolean;
  timeframe: boolean;
  crosshair: boolean;
}

export type View = "charts" | "compare" | "data";
export const MAX_COMPARE = 12;

export interface CompareState {
  ids: string[];
  basis: Basis;
  currency: CurrencyView;
}

export interface Workspace {
  view: View;
  compare: CompareState;
  layoutCount: LayoutCount;
  /** Always 4 entries; only the first `layoutCount` are shown. Hidden ones keep their state. */
  panels: PanelState[];
  active: number;
  links: Links;
  range: RangeKey;
  watchlistId: number | null;
  /** The saved layout this workspace was loaded from / last saved as, if any. */
  layoutId: number | null;
  layoutName: string | null;
}

export type WorkspaceAction =
  | { type: "select"; id: string | null }
  | { type: "timeframe"; value: Timeframe; panel?: number }
  | { type: "toggleIndicator"; id: string; panel?: number }
  | { type: "layout"; count: LayoutCount }
  | { type: "active"; index: number }
  | { type: "link"; key: keyof Links; value: boolean }
  | { type: "range"; value: RangeKey }
  | { type: "watchlist"; id: number | null }
  | { type: "loadLayout"; layout: SavedLayout }
  | { type: "layoutRef"; id: number | null; name: string | null }
  | { type: "view"; value: View | "toggle" }
  | { type: "compareAdd"; ids: string[] }
  | { type: "compareRemove"; id: string }
  | { type: "compareSet"; basis?: Basis; currency?: CurrencyView }
  | { type: "compareClear" };

/** Multi-timeframe by default so a 2- or 4-up layout is useful straight away. */
export const DEFAULT_TIMEFRAMES: Timeframe[] = ["1d", "1w", "1mo", "1d"];
export const MAX_PANELS = 4;

export function newPanel(index: number): PanelState {
  return { investmentId: null, timeframe: DEFAULT_TIMEFRAMES[index], indicators: [...DEFAULT_INDICATORS] };
}

export const INITIAL: Workspace = {
  view: "charts",
  compare: { ids: [], basis: "total", currency: "local" },
  layoutCount: 1,
  panels: Array.from({ length: MAX_PANELS }, (_, i) => newPanel(i)),
  active: 0,
  links: { symbol: true, timeframe: false, crosshair: true },
  range: "1Y",
  watchlistId: null,
  layoutId: null,
  layoutName: null,
};

export function selectedId(s: Workspace): string | null {
  return s.panels[s.active]?.investmentId ?? null;
}

const setAll = (panels: PanelState[], patch: Partial<PanelState>): PanelState[] => panels.map((p) => ({ ...p, ...patch }));
const setOne = (panels: PanelState[], i: number, patch: Partial<PanelState>): PanelState[] =>
  panels.map((p, k) => (k === i ? { ...p, ...patch } : p));

export function reducer(s: Workspace, a: WorkspaceAction): Workspace {
  switch (a.type) {
    case "select": {
      if (selectedId(s) === a.id && (!s.links.symbol || s.panels.every((p) => p.investmentId === a.id))) return s;
      return { ...s, panels: s.links.symbol ? setAll(s.panels, { investmentId: a.id }) : setOne(s.panels, s.active, { investmentId: a.id }) };
    }
    case "timeframe": {
      const target = a.panel ?? s.active;
      return { ...s, panels: s.links.timeframe ? setAll(s.panels, { timeframe: a.value }) : setOne(s.panels, target, { timeframe: a.value }) };
    }
    case "toggleIndicator": {
      const i = a.panel ?? s.active;
      return { ...s, panels: setOne(s.panels, i, { indicators: toggle(s.panels[i].indicators, a.id) }) };
    }
    case "layout": {
      if (a.count === s.layoutCount) return s;
      const src = s.panels[s.active];
      // Panels that become visible start on the current symbol (and timeframe, if linked).
      const panels = s.panels.map((p, i) =>
        i >= s.layoutCount && i < a.count
          ? { investmentId: src.investmentId, timeframe: s.links.timeframe ? src.timeframe : DEFAULT_TIMEFRAMES[i], indicators: [...s.panels[0].indicators] }
          : p);
      return { ...s, layoutCount: a.count, panels, active: Math.min(s.active, a.count - 1) };
    }
    case "active":
      return a.index === s.active || a.index < 0 || a.index >= s.layoutCount ? s : { ...s, active: a.index };
    case "link": {
      if (s.links[a.key] === a.value) return s;
      const links = { ...s.links, [a.key]: a.value };
      const src = s.panels[s.active];
      let panels = s.panels;
      if (a.value && a.key === "symbol") panels = setAll(panels, { investmentId: src.investmentId });
      if (a.value && a.key === "timeframe") panels = setAll(panels, { timeframe: src.timeframe });
      return { ...s, links, panels };
    }
    case "range": return { ...s, range: a.value };
    case "watchlist": return { ...s, watchlistId: a.id };
    case "loadLayout": return applyLayout(s, a.layout);
    case "layoutRef": return { ...s, layoutId: a.id, layoutName: a.name };
    case "view": {
      const view = a.value === "toggle" ? (s.view === "compare" ? "charts" : "compare") : a.value;
      if (view === s.view) return s;
      // First time in the compare view: start from what the user is already looking at.
      const seed = s.compare.ids.length === 0 && view === "compare"
        ? [...new Set(s.panels.slice(0, s.layoutCount).map((p) => p.investmentId).filter((x): x is string => !!x))]
        : s.compare.ids;
      return { ...s, view, compare: { ...s.compare, ids: seed } };
    }
    case "compareAdd": {
      const ids = [...new Set([...s.compare.ids, ...a.ids])].slice(0, MAX_COMPARE);
      return ids.length === s.compare.ids.length ? s : { ...s, compare: { ...s.compare, ids } };
    }
    case "compareRemove":
      return { ...s, compare: { ...s.compare, ids: s.compare.ids.filter((x) => x !== a.id) } };
    case "compareSet":
      return { ...s, compare: { ...s.compare, basis: a.basis ?? s.compare.basis, currency: a.currency ?? s.compare.currency } };
    case "compareClear": return { ...s, compare: { ...s.compare, ids: [] } };
  }
}

// ---------------------------------------------------------------------------- saved layouts
export function toLayoutInput(s: Workspace, name: string): LayoutInput {
  return {
    name,
    panel_count: s.layoutCount,
    link_symbol: s.links.symbol,
    link_timeframe: s.links.timeframe,
    link_crosshair: s.links.crosshair,
    panels: s.panels.slice(0, s.layoutCount).map((p, slot) => ({
      slot, investment_id: p.investmentId, timeframe: p.timeframe, indicators: p.indicators, options: { range: s.range },
    })),
  };
}

export function applyLayout(s: Workspace, l: SavedLayout): Workspace {
  const known = new Set(INDICATOR_PRESETS.map((p) => p.id));
  const panels = Array.from({ length: MAX_PANELS }, (_, i) => {
    const saved = l.panels.find((p) => p.slot === i);
    return saved
      ? { investmentId: saved.investment_id, timeframe: saved.timeframe, indicators: saved.indicators.filter((x) => known.has(x)) }
      : newPanel(i);
  });
  const range = l.panels.find((p) => p.slot === 0)?.options.range;
  return {
    ...s,
    layoutCount: l.panel_count,
    panels,
    active: 0,
    links: { symbol: l.link_symbol, timeframe: l.link_timeframe, crosshair: l.link_crosshair },
    range: range && RANGES.includes(range) ? range : s.range,
    layoutId: l.id,
    layoutName: l.name,
  };
}

// ---------------------------------------------------------------------------- persistence
/** Defensive restore: anything malformed in storage falls back to defaults. */
export function restore(raw: string | null): Workspace {
  if (!raw) return INITIAL;
  try {
    const j = JSON.parse(raw) as Partial<Workspace>;
    const known = new Set(INDICATOR_PRESETS.map((p) => p.id));
    const tf = (x: unknown, i: number): Timeframe => (x === "1d" || x === "1w" || x === "1mo" ? x : DEFAULT_TIMEFRAMES[i]);
    const panels = Array.from({ length: MAX_PANELS }, (_, i) => {
      const p = (Array.isArray(j.panels) ? j.panels[i] : undefined) as Partial<PanelState> | undefined;
      return {
        investmentId: typeof p?.investmentId === "string" ? p.investmentId : null,
        timeframe: tf(p?.timeframe, i),
        indicators: Array.isArray(p?.indicators) ? p!.indicators.filter((x) => known.has(x)) : [...DEFAULT_INDICATORS],
      };
    });
    const count: LayoutCount = j.layoutCount === 2 || j.layoutCount === 4 ? j.layoutCount : 1;
    const b = (x: unknown, d: boolean) => (typeof x === "boolean" ? x : d);
    const c = (j.compare ?? {}) as Partial<CompareState>;
    return {
      view: j.view === "compare" || j.view === "data" ? j.view : "charts",
      compare: {
        ids: Array.isArray(c.ids) ? [...new Set(c.ids.filter((x): x is string => typeof x === "string"))].slice(0, MAX_COMPARE) : [],
        basis: c.basis === "price" ? "price" : "total",
        currency: c.currency === "NZD" ? "NZD" : "local",
      },
      layoutCount: count,
      panels,
      active: typeof j.active === "number" && j.active >= 0 && j.active < count ? j.active : 0,
      links: { symbol: b(j.links?.symbol, true), timeframe: b(j.links?.timeframe, false), crosshair: b(j.links?.crosshair, true) },
      range: RANGES.includes(j.range as RangeKey) ? (j.range as RangeKey) : INITIAL.range,
      watchlistId: typeof j.watchlistId === "number" ? j.watchlistId : null,
      layoutId: typeof j.layoutId === "number" ? j.layoutId : null,
      layoutName: typeof j.layoutName === "string" ? j.layoutName : null,
    };
  } catch {
    return INITIAL;
  }
}
