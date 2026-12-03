export const VENUE_LABEL: Record<string, string> = {
  XNZE: "NZX",
  XASX: "ASX",
  XNAS: "Nasdaq",
  XNYS: "NYSE",
  ARCX: "NYSE Arca",
  XAMS: "Euronext AMS",
  XLON: "LSE",
};

export function venueLabel(mic: string | null | undefined, type?: string): string {
  if (type === "FX") return "FX";
  if (type === "FUND") return "Managed fund";
  return mic ? (VENUE_LABEL[mic] ?? mic) : "–";
}

export const TYPE_LABEL: Record<string, string> = {
  SHARE: "Share", ETF: "ETF", FUND: "Fund", INDEX: "Index", FX: "FX",
};
