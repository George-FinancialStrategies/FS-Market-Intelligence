/** Data-quality badges. Pure, so every chart and table can derive the same verdicts. */
import type { FetchInfo, Freshness, Provenance } from "../api/types";
import { fmtDate, fmtInstant } from "./format";

export type Tone = "ok" | "warn" | "bad" | "info" | "neutral";
export interface Badge {
  id: string;
  label: string;
  tone: Tone;
  title: string;
}

export interface BadgeInput {
  provenance: Provenance | null;
  freshness: Freshness | null;
  gaps?: string[];
  partialLastBar?: boolean;
  fetch?: FetchInfo | null;
}

const LICENCE: Record<string, { label: string; tone: Tone; title: string }> = {
  fixture: { label: "Synthetic fixture data", tone: "warn", title: "Generated sample data, not market data. Never use for advice." },
  unconfirmed: { label: "Licence unconfirmed", tone: "warn", title: "Market-data rights for this provider are not yet confirmed (docs/data-licensing/RIGHTS_MATRIX.md)." },
  personal: { label: "Personal-use licence", tone: "warn", title: "Self-serve tier: personal use only, not cleared for business use." },
  commercial: { label: "Commercial licence", tone: "ok", title: "Written commercial/internal rights confirmed." },
  manual_import: { label: "Manual import", tone: "info", title: "Imported from a file with source and source document." },
};

export function licenceBadge(licenceClass: string | null | undefined): Badge | null {
  if (!licenceClass) return null;
  const l = LICENCE[licenceClass] ?? { label: `Licence: ${licenceClass}`, tone: "warn" as Tone, title: "Unrecognised licence class" };
  return { id: "licence", ...l };
}

export function freshnessBadge(f: Pick<Freshness, "status" | "lag_sessions" | "last_bar_date" | "reason"> | null): Badge {
  if (!f || f.status === "no_data") return { id: "freshness", label: "No data", tone: "bad", title: f?.reason ?? "No data stored yet" };
  if (f.status === "stale") {
    const n = f.lag_sessions;
    return { id: "freshness", label: `Stale · ${n} session${n === 1 ? "" : "s"} behind`, tone: "bad", title: f.reason ?? "Latest bar is behind the latest session" };
  }
  return { id: "freshness", label: `Up to date · ${fmtDate(f.last_bar_date)}`, tone: "ok", title: "Latest completed session is stored" };
}

export function deriveBadges(i: BadgeInput): Badge[] {
  const out: Badge[] = [freshnessBadge(i.freshness)];
  const p = i.provenance;
  if (p) {
    const lic = licenceBadge(p.licence_class);
    if (lic) out.push(lic);
    out.push({
      id: "updated", label: `Updated ${fmtInstant(p.retrieved_at)}`, tone: "info",
      title: `Source: ${p.source}\nRetrieved: ${p.retrieved_at}\nSource timestamp: ${p.source_timestamp ?? "n/a"}`,
    });
    if (p.is_delayed) out.push({ id: "delayed", label: "Delayed / end-of-day", tone: "neutral", title: "Prices are not real-time" });
  }
  if (i.gaps && i.gaps.length) {
    out.push({ id: "gaps", label: `${i.gaps.length} gap${i.gaps.length === 1 ? "" : "s"}`, tone: "warn",
      title: `No bar stored for: ${i.gaps.slice(0, 8).map(fmtDate).join(", ")}${i.gaps.length > 8 ? " …" : ""}. Nothing is filled in.` });
  }
  if (i.partialLastBar) out.push({ id: "partial", label: "Bar still forming", tone: "info", title: "The latest weekly/monthly bar is incomplete" });
  if (i.fetch && (i.fetch.status === "failed" || i.fetch.status === "backoff")) {
    out.push({ id: "fetch", label: "Refresh failing", tone: "bad", title: i.fetch.error ?? `Provider backoff until ${i.fetch.backoff_until ?? "later"}` });
  }
  return out;
}
