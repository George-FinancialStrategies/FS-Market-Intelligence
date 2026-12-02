import { INDICATOR_PRESETS } from "../../lib/indicators";
import { RANGES, TIMEFRAMES } from "../../lib/ranges";
import type { RangeKey, Timeframe } from "../../api/types";

interface Props {
  timeframe: Timeframe;
  range: RangeKey;
  indicators: string[];
  onTimeframe: (t: Timeframe) => void;
  onRange: (r: RangeKey) => void;
  onToggle: (id: string) => void;
}

export function IndicatorBar({ timeframe, range, indicators, onTimeframe, onRange, onToggle }: Props) {
  return (
    <div className="controls">
      <div className="btns" role="group" aria-label="Timeframe">
        {TIMEFRAMES.map((t) => (
          <button key={t.key} className={t.key === timeframe ? "on" : ""} onClick={() => onTimeframe(t.key)}
            title={`${t.label === "D" ? "Daily" : t.label === "W" ? "Weekly" : "Monthly"} (${t.hotkey.toUpperCase()})`}>
            {t.label}
          </button>
        ))}
      </div>
      <div className="btns" role="group" aria-label="Range">
        {RANGES.map((r) => (
          <button key={r} className={r === range ? "on" : ""} onClick={() => onRange(r)}>{r}</button>
        ))}
      </div>
      <div className="btns chips" role="group" aria-label="Indicators">
        {INDICATOR_PRESETS.map((p) => (
          <button key={p.id} className={indicators.includes(p.id) ? "on" : ""} aria-pressed={indicators.includes(p.id)}
            onClick={() => onToggle(p.id)} title={p.group === "pane" ? "Separate pane" : "Overlay on price"}>
            {p.label}
          </button>
        ))}
      </div>
    </div>
  );
}
