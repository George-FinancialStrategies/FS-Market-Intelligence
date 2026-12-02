import {
  AreaSeries,
  CandlestickSeries,
  ColorType,
  CrosshairMode,
  HistogramSeries,
  LineSeries,
  createChart,
  type IChartApi,
  type ISeriesApi,
  type SeriesType,
} from "lightweight-charts";
import type { ChartPlan, SeriesKind, SeriesPlan } from "./chartPlan";

const DEFINITIONS = {
  candles: CandlestickSeries,
  area: AreaSeries,
  line: LineSeries,
  histogram: HistogramSeries,
} satisfies Record<SeriesKind, unknown>;

/** Thin wrapper over TradingView Lightweight Charts (Apache-2.0). Owns one chart instance. */
export class ChartController {
  private chart: IChartApi;
  private series: ISeriesApi<SeriesType>[] = [];

  constructor(el: HTMLElement) {
    this.chart = createChart(el, {
      autoSize: true,
      layout: {
        background: { type: ColorType.Solid, color: "transparent" },
        textColor: "#8b97a8",
        panes: { separatorColor: "#2a3442", separatorHoverColor: "#3a4658" },
      },
      grid: { vertLines: { color: "#1f2733" }, horzLines: { color: "#1f2733" } },
      rightPriceScale: { borderColor: "#2a3442" },
      timeScale: { borderColor: "#2a3442", rightOffset: 4 },
      crosshair: { mode: CrosshairMode.Normal },
    });
  }

  /** Replace everything on the chart with `plan`. */
  apply(plan: ChartPlan): void {
    for (const s of this.series) this.chart.removeSeries(s);
    this.series = [];
    for (const sp of plan.series) this.series.push(this.add(sp));
    const panes = this.chart.panes();
    plan.paneStretch.forEach((f, i) => panes[i]?.setStretchFactor(f));
  }

  private add(sp: SeriesPlan): ISeriesApi<SeriesType> {
    const options: Record<string, unknown> = { ...sp.options };
    if (sp.priceScaleId) options.priceScaleId = sp.priceScaleId;
    if (sp.fixedRange) {
      const [minValue, maxValue] = sp.fixedRange;
      options.autoscaleInfoProvider = () => ({ priceRange: { minValue, maxValue } });
    }
    const s = this.chart.addSeries(DEFINITIONS[sp.kind] as never, options as never, sp.pane) as ISeriesApi<SeriesType>;
    if (sp.scaleMargins) s.priceScale().applyOptions({ scaleMargins: sp.scaleMargins });
    s.setData(sp.data as never);
    for (const pl of sp.priceLines ?? []) {
      s.createPriceLine({ price: pl.price, color: pl.color, lineWidth: 1, lineStyle: 2, axisLabelVisible: true, title: pl.title });
    }
    return s;
  }

  setVisibleRange(from: string, to: string): void {
    this.chart.timeScale().setVisibleRange({ from, to } as never);
  }

  fit(): void {
    this.chart.timeScale().fitContent();
  }

  destroy(): void {
    this.chart.remove();
    this.series = [];
  }
}
