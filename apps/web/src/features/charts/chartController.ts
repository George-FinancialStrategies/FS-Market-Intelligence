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
  type MouseEventParams,
  type SeriesType,
} from "lightweight-charts";
import type { ChartPlan, SeriesKind, SeriesPlan } from "./chartPlan";
import { nearestIndexAtOrBefore, timeToString, type ChartTime } from "./crosshair";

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
  private priceSeries: ISeriesApi<SeriesType> | null = null;
  private times: string[] = [];
  private closes: number[] = [];
  private shown: string | null = null;
  /** Last time we pushed programmatically; the resulting chart event is ours, not the user's. */
  private lastSet: string | null | undefined;
  private onShown?: (time: string | null) => void;
  private unsubscribe: (() => void) | null = null;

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
    this.priceSeries = null;
    for (const sp of plan.series) {
      const s = this.add(sp);
      this.series.push(s);
      if (sp.id === "price") this.priceSeries = s;
    }
    const price = plan.series.find((s) => s.id === "price");
    this.times = (price?.data ?? []).map((d) => d.time);
    this.closes = (price?.data ?? []).map((d) => d.close ?? d.value ?? 0);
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

  // ------------------------------------------------------------------ crosshair linking
  /** Called with the time under the pointer (null when it leaves). Programmatic moves are not reported. */
  onCrosshair(cb: (time: string | null) => void): () => void {
    const handler = (param: MouseEventParams) => {
      const t = timeToString(param.time as ChartTime | undefined);
      if (t === this.lastSet) return;           // echo of our own setCrosshair
      this.lastSet = undefined;
      this.setShown(t);
      cb(t);
    };
    this.chart.subscribeCrosshairMove(handler);
    this.unsubscribe = () => this.chart.unsubscribeCrosshairMove(handler);
    return this.unsubscribe;
  }

  /** Show the crosshair at the bar containing `time` (latest bar at or before it), or hide it. */
  setCrosshair(time: string | null): void {
    const i = time === null ? -1 : nearestIndexAtOrBefore(this.times, time);
    if (i < 0 || !this.priceSeries) {
      this.lastSet = null;
      this.chart.clearCrosshairPosition();
      this.setShown(null);
      return;
    }
    this.lastSet = this.times[i];
    this.chart.setCrosshairPosition(this.closes[i], this.times[i] as never, this.priceSeries);
    this.setShown(this.times[i]);
  }

  /** The bar time the crosshair currently sits on (user hover or linked), for badges and tests. */
  get crosshairTime(): string | null {
    return this.shown;
  }

  onCrosshairShown(cb: (time: string | null) => void): void {
    this.onShown = cb;
  }

  private setShown(t: string | null): void {
    this.shown = t;
    this.onShown?.(t);
  }

  destroy(): void {
    this.unsubscribe?.();
    this.chart.remove();
    this.series = [];
  }
}
