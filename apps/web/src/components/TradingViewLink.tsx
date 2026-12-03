interface Props {
  url: string | null | undefined;
  label?: string;
  ticker?: string | null;
  className?: string;
  icon?: boolean;
}

/**
 * "Open in TradingView": a plain external link to the public chart for this ticker. TradingView data is
 * never fetched or embedded here (its licence does not allow private commercial use of widgets).
 */
export function TradingViewLink({ url, ticker, label = "TradingView ↗", className = "tvlink", icon = false }: Props) {
  if (!url) return null;
  return (
    <a
      className={className}
      href={url}
      target="_blank"
      rel="noopener noreferrer"
      data-testid="tv-link"
      aria-label={`Open ${ticker ?? "instrument"} in TradingView`}
      title="Open in TradingView (new tab)"
      onClick={(e) => e.stopPropagation()}
      onMouseDown={(e) => e.stopPropagation()}
    >
      {icon ? "↗" : label}
    </a>
  );
}
