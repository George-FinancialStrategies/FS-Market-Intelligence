import { useEffect, useMemo, useRef } from "react";
import { api } from "../../api/client";
import { QualityBadges } from "../../components/QualityBadges";
import { TradingViewLink } from "../../components/TradingViewLink";
import { fmtPrice } from "../../lib/format";
import { specsFor } from "../../lib/indicators";
import { fetchStart, todayIso, visibleWindow } from "../../lib/ranges";
import { useAsync } from "../../lib/useAsync";
import { TYPE_LABEL, venueLabel } from "../../lib/venues";
import { useUi, useWorkspace } from "../../state/workspace";
import { buildPlan } from "./chartPlan";
import { ChartController } from "./chartController";
import { IndicatorBar } from "./IndicatorBar";

/** One chart panel. Reads its symbol, timeframe and indicators from the workspace by index. */
export function ChartPanel({ index }: { index: number }) {
  const { state, dispatch } = useWorkspace();
  const ui = useUi();
  const panel = state.panels[index];
  const id = panel.investmentId;
  const compact = state.layoutCount > 1;
  const isActive = state.active === index;
  const linkCrosshair = state.links.crosshair;

  const host = useRef<HTMLDivElement>(null);
  const controller = useRef<ChartController | null>(null);

  const detail = useAsync(() => (id ? api.investment(id) : Promise.resolve(null)), [id]);
  const specs = specsFor(panel.indicators);
  const start = fetchStart(state.range, todayIso());

  const data = useAsync(async (signal) => {
    if (!id) return null;
    const bars = await api.bars(id, panel.timeframe, start, signal);
    const ind = specs.length ? await api.indicators(id, panel.timeframe, specs, start, signal) : null;
    return { bars, ind };
  }, [id, panel.timeframe, start, specs.join("|")]);

  // One chart instance per panel for the life of the component.
  useEffect(() => {
    if (!host.current) return;
    const el = host.current;
    const c = new ChartController(el);
    c.onCrosshairShown((t) => el.setAttribute("data-crosshair", t ?? ""));
    controller.current = c;
    return () => { c.destroy(); controller.current = null; };
  }, []);

  // Crosshair: always track my own pointer (it feeds the panel's readout); share it with the other
  // panels only while the crosshair link is on.
  useEffect(() => {
    const c = controller.current;
    if (!c) return;
    const busId = `panel-${index}`;
    const off = c.onCrosshair((t) => { if (linkCrosshair) ui.crosshair.publish(busId, t); });
    const unsub = linkCrosshair ? ui.crosshair.subscribe(busId, (t) => c.setCrosshair(t)) : () => undefined;
    if (!linkCrosshair) c.setCrosshair(null);       // drop any crosshair left over from a linked move
    ui.crosshair.reset();
    return () => { off(); unsub(); };
  }, [linkCrosshair, index, ui.crosshair]);

  const d = data.data;
  const plan = useMemo(() => (d ? buildPlan(d.bars.bars, d.ind?.indicators ?? []) : null), [d]);
  useEffect(() => {
    const c = controller.current;
    if (!c) return;
    if (!d || !plan) { c.apply({ series: [], paneStretch: [1], candles: false, notices: [] }); return; }
    c.apply(plan);
    if (d.bars.bars.length) {
      const w = visibleWindow(state.range, d.bars.bars[0].time, d.bars.bars[d.bars.bars.length - 1].time);
      c.setVisibleRange(w.from, w.to);
    }
  }, [d, plan, state.range]);

  const info = detail.data;
  const ticker = info?.identifiers.find((i) => i.scheme === "TICKER" && !i.valid_to)?.value ?? "";
  const last = d?.bars.bars[d.bars.bars.length - 1];
  const notices = [...(plan?.notices ?? []), ...(d?.ind?.warnings ?? [])];

  const addToList = async () => {
    if (!id) return;
    if (state.watchlistId === null) { ui.toast("Choose a watchlist first", "bad"); return; }
    try {
      const r = await api.addItem(state.watchlistId, id);
      ui.toast(r.added ? "Added to watchlist" : "Already in this watchlist", r.added ? "ok" : "info");
      ui.bumpWatchlists();
    } catch (e) { ui.toast(e instanceof Error ? e.message : "Could not add", "bad"); }
  };

  return (
    <section
      className={`chart-panel card${compact ? " compact" : ""}${compact && isActive ? " active" : ""}`}
      aria-label={`Chart ${index + 1}`}
      data-testid={`chart-panel-${index}`}
      data-symbol={ticker}
      data-timeframe={panel.timeframe}
      onMouseDown={() => dispatch({ type: "active", index })}
    >
      <div className="charthead">
        <div className="titles">
          <h2>
            <span className="sym">{ticker || (id ? "…" : "Empty")}</span> <span className="nm">{info?.fs_name ?? ""}</span>
          </h2>
          <div className="sub">
            {info ? `${TYPE_LABEL[info.type] ?? info.type} · ${venueLabel(info.venue_mic, info.type)} · ${info.currency}` : id ? "" : "Pick an investment with Ctrl+K"}
            {last && <> · Last <strong>{fmtPrice(last.close, info?.currency)}</strong></>}
            {info && info.approved_status !== "approved" && <em className="tag">{info.approved_status}</em>}
          </div>
        </div>
        {id && (
          <div className="btns">
            <TradingViewLink url={info?.tradingview_url} ticker={ticker} className="tvlink btnlike" />
            <button onClick={() => ui.openAlertDialog(id)} title="Create an alert for this instrument (A)" aria-label="Create alert">🔔 Alert</button>
            <button onClick={addToList} title="Add to the selected watchlist">＋ Watchlist</button>
          </div>
        )}
      </div>

      {id && (
        <IndicatorBar timeframe={panel.timeframe} indicators={panel.indicators} compact={compact}
          onTimeframe={(value) => dispatch({ type: "timeframe", value, panel: index })}
          onToggle={(ind) => dispatch({ type: "toggleIndicator", id: ind, panel: index })} />
      )}

      {d && <QualityBadges provenance={d.bars.provenance} freshness={d.bars.freshness} gaps={d.bars.gaps}
        partialLastBar={d.ind?.partial_last_bar} fetch={d.bars.fetch} />}

      <div className="chart-wrap">
        <div ref={host} className="chart" data-testid={`chart-${index}`} />
        {!id && <div className="overlay">No investment selected. Press <kbd>Ctrl</kbd> <kbd>K</kbd> or pick one from the watchlist.</div>}
        {id && data.loading && <div className="overlay">Loading…</div>}
        {data.error && (
          <div className="overlay error" role="alert">
            <p>{data.error}</p>
            <button onClick={data.reload}>Retry</button>
          </div>
        )}
        {d && d.bars.bars.length === 0 && !data.loading && (
          <div className="overlay">No data stored for this instrument yet{d.bars.fetch?.error ? `: ${d.bars.fetch.error}` : "."}</div>
        )}
      </div>

      {notices.length > 0 && (compact
        ? <div className="notices compact-note" title={notices.join("\n")}>⚠ {notices.length} note{notices.length === 1 ? "" : "s"} (hover)</div>
        : <ul className="notices">{notices.map((n, i) => <li key={i}>{n}</li>)}</ul>)}
    </section>
  );
}
