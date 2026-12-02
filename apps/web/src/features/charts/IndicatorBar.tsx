import { useEffect, useRef, useState } from "react";
import { INDICATOR_PRESETS } from "../../lib/indicators";
import { TIMEFRAMES } from "../../lib/ranges";
import type { Timeframe } from "../../api/types";

interface Props {
  timeframe: Timeframe;
  indicators: string[];
  compact: boolean;
  onTimeframe: (t: Timeframe) => void;
  onToggle: (id: string) => void;
}

export function IndicatorMenu({ indicators, onToggle }: Pick<Props, "indicators" | "onToggle">) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent) => { if (!ref.current?.contains(e.target as Node)) setOpen(false); };
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(false); };
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", esc);
    return () => { document.removeEventListener("mousedown", close); document.removeEventListener("keydown", esc); };
  }, [open]);
  return (
    <div className="menu" ref={ref}>
      <button aria-haspopup="true" aria-expanded={open} onClick={() => setOpen((o) => !o)}>
        Indicators ({indicators.length}) ▾
      </button>
      {open && (
        <div className="popover" role="menu" aria-label="Indicators">
          {INDICATOR_PRESETS.map((p) => (
            <button key={p.id} role="menuitemcheckbox" aria-checked={indicators.includes(p.id)}
              className={indicators.includes(p.id) ? "on" : ""} onClick={() => onToggle(p.id)}>
              {indicators.includes(p.id) ? "✓ " : ""}{p.label}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

export function IndicatorBar({ timeframe, indicators, compact, onTimeframe, onToggle }: Props) {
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
      {compact ? (
        <IndicatorMenu indicators={indicators} onToggle={onToggle} />
      ) : (
        <div className="btns chips" role="group" aria-label="Indicators">
          {INDICATOR_PRESETS.map((p) => (
            <button key={p.id} className={indicators.includes(p.id) ? "on" : ""} aria-pressed={indicators.includes(p.id)}
              onClick={() => onToggle(p.id)} title={p.group === "pane" ? "Separate pane" : "Overlay on price"}>
              {p.label}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
