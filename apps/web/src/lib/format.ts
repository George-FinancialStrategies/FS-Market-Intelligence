const NZ = "Pacific/Auckland";

export function fmtPrice(v: number | null | undefined, currency?: string): string {
  if (v === null || v === undefined || Number.isNaN(v)) return "–";
  const digits = Math.abs(v) < 1 ? 4 : 2;
  const s = v.toLocaleString("en-NZ", { minimumFractionDigits: digits, maximumFractionDigits: digits });
  return currency ? `${s} ${currency}` : s;
}

export function fmtPct(v: number | null | undefined, digits = 2): string {
  if (v === null || v === undefined || Number.isNaN(v)) return "–";
  const s = (v * 100).toFixed(digits);
  return `${v > 0 ? "+" : ""}${s}%`;
}

export function pctClass(v: number | null | undefined): "up" | "down" | "" {
  if (v === null || v === undefined || v === 0) return "";
  return v > 0 ? "up" : "down";
}

/** "27 Nov 2026" for an ISO date (YYYY-MM-DD). No timezone shift: it is a session date. */
export function fmtDate(iso: string | null | undefined): string {
  if (!iso) return "–";
  const [y, m, d] = iso.slice(0, 10).split("-").map(Number);
  return new Date(Date.UTC(y, m - 1, d)).toLocaleDateString("en-NZ", {
    day: "numeric",
    month: "short",
    year: "numeric",
    timeZone: "UTC",
  });
}

/** "27 Nov, 4:05 pm" in Auckland time for a UTC instant. */
export function fmtInstant(iso: string | null | undefined): string {
  if (!iso) return "–";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "–";
  return d.toLocaleString("en-NZ", {
    day: "numeric",
    month: "short",
    hour: "numeric",
    minute: "2-digit",
    timeZone: NZ,
  });
}

export function fmtVolume(v: number): string {
  if (v >= 1e9) return `${(v / 1e9).toFixed(2)}B`;
  if (v >= 1e6) return `${(v / 1e6).toFixed(2)}M`;
  if (v >= 1e3) return `${(v / 1e3).toFixed(1)}K`;
  return String(Math.round(v));
}

/** Unsigned percentage (volatility, weights). */
export function fmtPlainPct(v: number | null | undefined, digits = 1): string {
  if (v === null || v === undefined || Number.isNaN(v)) return "–";
  return `${(v * 100).toFixed(digits)}%`;
}
