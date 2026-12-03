/** Data-quality badges for a row of the comparison table. Pure. */
import type { CompareMeta, CompareRow } from "../api/types";
import { freshnessBadge, licenceBadge, type Badge } from "./badges";
import { fmtDate, fmtInstant } from "./format";

const num = (flag: string, prefix: string): number | null =>
  flag.startsWith(prefix) ? Number(flag.slice(prefix.length)) : null;

export function flagBadge(flag: string): Badge | null {
  const gaps = num(flag, "gaps:");
  if (gaps !== null) return { id: "gaps", label: `${gaps} gap${gaps === 1 ? "" : "s"}`, tone: "warn", title: `${gaps} expected session(s) have no stored bar. Nothing is filled in.` };
  const fx = num(flag, "fx_missing:");
  if (fx !== null) return { id: "fx_missing", label: `${fx} FX gap${fx === 1 ? "" : "s"}`, tone: "warn", title: `${fx} observation(s) dropped because no exchange rate exists for that date.` };
  if (flag.startsWith("split_already_applied:")) {
    return { id: "split", label: "Provider split-adjusted", tone: "info", title: `The provider's closes already reflect the ${flag.split(":")[1]} split, so it was not applied again.` };
  }
  switch (flag) {
    case "stale": return null;                                    // shown by the freshness badge
    case "adjusted_close_mismatch": return { id: "adjmismatch", label: "Adjustment mismatch", tone: "bad", title: "Total return differs from the provider's adjusted close by more than 1%. Check the split/dividend ledger." };
    case "fund_nav": return { id: "fundnav", label: "Fund NAV", tone: "info", title: "Managed-fund unit price imported from a file, compared on real valuation dates only." };
    case "multiple_sources": return { id: "multisrc", label: "Multiple NAV sources", tone: "warn", title: "More than one source supplied a NAV for the same date; the latest import was used." };
    case "period_under_1y": return { id: "short", label: "< 1 year", tone: "neutral", title: "Annualised return is not shown for periods shorter than a year." };
    case "returns_excluded_for_missing_sessions": return { id: "skipped", label: "Returns skipped over gaps", tone: "warn", title: "Daily returns that span a missing session were excluded from volatility, not stretched." };
    case "insufficient_data": return { id: "insufficient", label: "Insufficient data", tone: "bad", title: "Fewer than two observations in the window." };
    default: return { id: `flag-${flag}`, label: flag, tone: "neutral", title: flag };
  }
}

export function rowBadges(row: CompareRow, meta: CompareMeta | undefined): Badge[] {
  const out: Badge[] = [];
  const f = meta?.freshness ?? null;
  if (meta?.type === "FUND" && f && f.status !== "no_data") {
    out.push(f.is_stale
      ? { id: "freshness", label: `Stale · last NAV ${fmtDate(f.last_bar_date)}`, tone: "bad", title: f.reason ?? "Valuation is older than this fund's threshold" }
      : { id: "freshness", label: `Up to date · NAV ${fmtDate(f.last_bar_date)}`, tone: "ok", title: "Latest valuation is within this fund's expected cadence" });
  } else {
    out.push(freshnessBadge(f ? { status: f.status, lag_sessions: f.lag_sessions ?? 0, last_bar_date: f.last_bar_date, reason: f.reason } : null));
  }
  const p = meta?.provenance;
  if (p) {
    const lic = licenceBadge(p.licence_class);
    if (lic) out.push(lic);
    out.push({
      id: "updated", label: `Updated ${fmtInstant(p.retrieved_at)}`, tone: "info",
      title: `Source: ${p.source}${p.source_document ? ` (${p.source_document})` : ""}\nRetrieved: ${p.retrieved_at}\nSource timestamp: ${p.source_timestamp ?? "n/a"}`,
    });
  }
  for (const flag of row.flags) {
    const b = flagBadge(flag);
    if (b) out.push(b);
  }
  if (meta?.fx) out.push({ id: "fx", label: `Converted via ${meta.fx}`, tone: "info", title: "Returns are in NZD: (1 + local return) × (1 + FX return) − 1. Same-day rates only, nothing carried forward." });
  return out;
}
