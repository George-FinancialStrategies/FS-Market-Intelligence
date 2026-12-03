import { LineChart } from "echarts/charts";
import { DataZoomComponent, GridComponent, MarkLineComponent, TooltipComponent } from "echarts/components";
import * as echarts from "echarts/core";
import { CanvasRenderer } from "echarts/renderers";
import { useEffect, useRef } from "react";
import type { CompareResponse } from "../../api/types";
import { breakCount, buildOption, startValues } from "./comparePlan";

echarts.use([LineChart, GridComponent, TooltipComponent, MarkLineComponent, DataZoomComponent, CanvasRenderer]);

/** Indexed-to-100 comparison chart (ECharts: non-OHLC view). Exposes what it drew as data-* attributes. */
export default function CompareChart({ data }: { data: CompareResponse }) {
  const host = useRef<HTMLDivElement>(null);
  const chart = useRef<echarts.ECharts | null>(null);

  useEffect(() => {
    if (!host.current) return;
    const c = echarts.init(host.current, undefined, { renderer: "canvas" });
    chart.current = c;
    const ro = new ResizeObserver(() => c.resize());
    ro.observe(host.current);
    return () => { ro.disconnect(); c.dispose(); chart.current = null; };
  }, []);

  useEffect(() => {
    chart.current?.setOption(buildOption(data) as never, { notMerge: true });
  }, [data]);

  const starts = startValues(data);
  return (
    <div
      ref={host}
      className="compare-chart"
      data-testid="compare-chart"
      data-series-count={data.series.length}
      data-base-date={data.window.base_date}
      data-end-date={data.window.end_date}
      data-start-values={starts.map((v) => (v === null ? "none" : v.toFixed(6))).join(",")}
      data-break-count={breakCount(data)}
      data-basis={data.basis}
      data-currency={data.currency}
      role="img"
      aria-label={`Indexed to 100 on ${data.window.base_date}: ${data.series.map((s) => s.ticker ?? s.name).join(", ")}`}
    />
  );
}
