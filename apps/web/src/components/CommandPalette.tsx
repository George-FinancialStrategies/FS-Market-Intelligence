import { useEffect, useRef, useState } from "react";
import { api } from "../api/client";
import type { SearchHit } from "../api/types";
import { TYPE_LABEL, venueLabel } from "../lib/venues";
import { loadRecents, pushRecent, useUi } from "../state/workspace";

export function CommandPalette({ onSelect }: { onSelect: (hit: SearchHit) => void }) {
  const { paletteOpen, setPaletteOpen } = useUi();
  const [query, setQuery] = useState("");
  const [hits, setHits] = useState<SearchHit[]>([]);
  const [active, setActive] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [settled, setSettled] = useState("");   // the query the current hits answer
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (paletteOpen) {
      setQuery("");
      setActive(0);
      setError(null);
      setSettled("");
      setHits(loadRecents());
      setTimeout(() => inputRef.current?.focus(), 0);
    }
  }, [paletteOpen]);

  useEffect(() => {
    if (!paletteOpen) return;
    if (!query.trim()) { setHits(loadRecents()); setActive(0); return; }
    const ctl = new AbortController();
    const t = setTimeout(() => {
      api.search(query.trim(), ctl.signal).then(
        (r) => { setHits(r); setSettled(query.trim()); setActive(0); setError(null); },
        (e: unknown) => { if (!ctl.signal.aborted) setError(e instanceof Error ? e.message : "Search failed"); },
      );
    }, 120);
    return () => { clearTimeout(t); ctl.abort(); };
  }, [query, paletteOpen]);

  if (!paletteOpen) return null;

  const choose = (hit: SearchHit | undefined) => {
    if (!hit) return;
    pushRecent(hit);
    setPaletteOpen(false);
    onSelect(hit);
  };

  const onKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === "ArrowDown") { e.preventDefault(); setActive((a) => Math.min(hits.length - 1, a + 1)); }
    else if (e.key === "ArrowUp") { e.preventDefault(); setActive((a) => Math.max(0, a - 1)); }
    else if (e.key === "Enter") { e.preventDefault(); choose(hits[active]); }
    else if (e.key === "Escape") { e.preventDefault(); setPaletteOpen(false); }
  };

  return (
    <div className="palette-backdrop" onMouseDown={() => setPaletteOpen(false)}>
      <div className="palette" role="dialog" aria-label="Search investments" onMouseDown={(e) => e.stopPropagation()}>
        <input
          ref={inputRef}
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          onKeyDown={onKeyDown}
          placeholder="Ticker, name or ISIN"
          role="combobox"
          aria-expanded="true"
          aria-controls="palette-results"
          aria-activedescendant={hits[active] ? `hit-${hits[active].id}` : undefined}
        />
        <ul id="palette-results" role="listbox">
          {!query.trim() && hits.length > 0 && <li className="palette-head">Recent</li>}
          {(query.trim() ? settled === query.trim() : true) && hits.map((h, i) => (
            <li
              key={h.id}
              id={`hit-${h.id}`}
              role="option"
              aria-selected={i === active}
              className={i === active ? "active" : ""}
              onMouseEnter={() => setActive(i)}
              onClick={() => choose(h)}
            >
              <span className="sym">{h.ticker ?? "–"}</span>
              <span className="nm">{h.name}</span>
              <span className="meta">
                {TYPE_LABEL[h.type] ?? h.type} · {venueLabel(h.venue_mic, h.type)} · {h.currency}
                {h.approved_status !== "approved" && <em className="tag">{h.approved_status}</em>}
              </span>
            </li>
          ))}
          {query.trim() && settled !== query.trim() && !error && <li className="palette-empty">Searching…</li>}
          {query.trim() && settled === query.trim() && hits.length === 0 && !error && (
            <li className="palette-empty">No matches for “{query}”</li>
          )}
          {error && <li className="palette-empty bad">{error}</li>}
        </ul>
        <div className="palette-foot"><kbd>↑</kbd><kbd>↓</kbd> navigate <kbd>Enter</kbd> open <kbd>Esc</kbd> close</div>
      </div>
    </div>
  );
}
