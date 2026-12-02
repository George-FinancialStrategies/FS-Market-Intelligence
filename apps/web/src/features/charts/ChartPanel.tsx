import { useEffect, useMemo, useRef } from "react";
import { api } from "../../api/client";
import type { RangeKey, Timeframe } from "../../api/types";
import { QualityBadges } from "../../components/QualityBadges";
import { fmtPrice } from "../../lib/format";
import { specsFor } from "../../lib/indicators";
import { fetchStart, todayIso, visibleWindow } from "../../lib/ranges";
import { useAsync } from "../../lib/useAsync";
import { TYPE_LABEL, venueLabel } from "../../lib/venues";
import { useUi, useWorkspace } from "../../state/workspace";
import { buildPlan } from "./chartPlan";
import { ChartController } from "./chartController";
import { IndicatorBar } from "./IndicatorBar";

interface Props {
  investmentId: string;
  timeframe: Timeframe;
  range: RangeKey;
  indicatorIds: string[];
  onTimeframe: (t: Timeframe) => void;
  onRange: (r: RangeKey) => void;
  onToggleIndicator: (id: string) => void;
}

export function ChartPanel(p: Props) {
  const { state } = useWorkspace();
  const { toast, bumpWatchlists } = useUi();
  const host = useRef<HTMLDivElement>(null);
  const controller = useRef<ChartController | null>(null);

  const detail = useAsync(() => api.investment(p.investmentId), [p.investmentId]);
  const specs = specsFor(p.indicatorIds);
  const start = fetchStart(p.range, todayIso());

  const data = useAsync(async (signal) => {
    const bars = await api.bars(p.investmentId, p.timeframe, start, signal);
    const ind = specs.length ? await api.indicators(p.investmentId, p.timeframe, specs, start, signal) : null;
    return { bars, ind };
  }, [p.investmentId, p.timeframe, start, specs.join("|")]);

  useEffect(() => {
    if (!host.current) return;
    controller.current = new ChartController(host.current);
    return () => { controller.current?.destroy(); controller.current = null; };
  }, []);

  const d = data.data;
  const plan = useMemo(() => (d ? buildPlan(d.bars.bars, d.ind?.indicators ?? []) : null), [d]);
  useEffect(() => {
    const c = controller.current;
    if (!c || !d || !plan) return;
    c.apply(plan);
    if (d.bars.bars.length) {
      const w = visibleWindow(p.range, d.bars.bars[0].time, d.bars.bars[d.bars.bars.length - 1].time);
      c.setVisibleRange(w.from, w.to);
    }
  }, [d, plan, p.range]);

  const info = detail.data;
  const ticker = info?.identifiers.find((i) => i.scheme === "TICKER" && !i.valid_to)?.value ?? "";
  const last = d?.bars.bars[d.bars.bars.length - 1];
  const notices = [...(plan?.notices ?? []), ...(d?.ind?.warnings ?? [])];

  const addToList = async () => {
    if (state.watchlistId === null) { toast("Choose a watchlist first", "bad"); return; }
    try {
      const r = await api.addItem(state.watchlistId, p.investmentId);
      toast(r.added ? "Added to watchlist" : "Already in this watchlist", r.added ? "ok" : "info");
      bumpWatchlists();
    } catch (e) { toast(e instanceof Error ? e.message : "Could not add", "bad"); }
  };

  return (
    <section className="chart-panel card" aria-label="Chart">
      <div className="charthead">
        <div>
          <h2>
            <span className="sym">{ticker}</span> {info?.fs_name ?? ""}
          </h2>
          <div className="sub">
            {info ? `${TYPE_LABEL[info.type] ?? info.type} · ${venueLabel(info.venue_mic, info.type)} · ${info.currency}` : ""}
            {last && <> · Last close <strong>{fmtPrice(last.close, info?.currency)}</strong></>}
            {info && info.approved_status !== "approved" && <em className="tag">{info.approved_status}</em>}
          </div>
        </div>
        <div className="btns">
          <button onClick={addToList} title="Add to the selected watchlist">＋ Watchlist</button>
        </div>
      </div>

      <IndicatorBar timeframe={p.timeframe} range={p.range} indicators={p.indicatorIds}
        onTimeframe={p.onTimeframe} onRange={p.onRange} onToggle={p.onToggleIndicator} />

      {d && <QualityBadges provenance={d.bars.provenance} freshness={d.bars.freshness} gaps={d.bars.gaps}
        partialLastBar={d.ind?.partial_last_bar} fetch={d.bars.fetch} />}

      <div className="chart-wrap">
        <div ref={host} className="chart" data-testid="chart" />
        {data.loading && <div className="overlay">Loading…</div>}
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

      {notices.length > 0 && (
        <ul className="notices">{notices.map((n, i) => <li key={i}>{n}</li>)}</ul>
      )}
    </section>
  );
}
