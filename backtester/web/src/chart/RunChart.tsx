import {
  CandlestickSeries,
  createChart,
  createSeriesMarkers,
  type IChartApi,
  type ISeriesApi,
  type ISeriesMarkersPluginApi,
  LineSeries,
  type Time,
} from "lightweight-charts";
import { useEffect, useRef } from "react";
import type { Chart, Trade } from "@/api/queries";
import { crosshairTime, tickMark } from "@/lib/time";
import { candles, LINE_COLORS, lines, markers } from "./series";

type Props = { chart: Chart; trades: Trade[]; zone: string; digits: number };

type Handles = {
  chart: IChartApi;
  candles: ISeriesApi<"Candlestick">;
  markers: ISeriesMarkersPluginApi<Time>;
  lines: ISeriesApi<"Line">[];
};

/** Candlesticks, trade markers and recorded lines of one run (AC-24–AC-26, AC-28). Created once;
 * data goes in with `setData`, never through React state (skill `react-spa` rule 6). The counts it
 * drew sit on the container (`data-bars`, `data-markers`, `data-lines`) for the e2e test. */
export function RunChart({ chart, trades, zone, digits }: Props) {
  const container = useRef<HTMLDivElement | null>(null);
  const handles = useRef<Handles | null>(null);

  useEffect(() => {
    const el = container.current;
    if (!el) return;
    const seconds = (time: Time) => (typeof time === "number" ? time : 0);
    const api = createChart(el, {
      autoSize: true,
      timeScale: {
        timeVisible: true,
        tickMarkFormatter: (time: Time, kind: number) => tickMark(seconds(time), zone, kind),
      },
      localization: { timeFormatter: (time: Time) => crosshairTime(seconds(time), zone) },
    });
    const series = api.addSeries(CandlestickSeries, {
      priceFormat: { type: "price", precision: digits, minMove: 10 ** -digits },
    });
    handles.current = {
      chart: api,
      candles: series,
      markers: createSeriesMarkers(series, []),
      lines: [],
    };
    return () => {
      handles.current = null;
      api.remove();
    };
  }, [zone, digits]);

  useEffect(() => {
    const h = handles.current;
    const el = container.current;
    if (!h || !el) return;
    const bars = candles(chart);
    h.candles.setData(bars);
    for (const line of h.lines) h.chart.removeSeries(line);
    const drawn = lines(chart);
    h.lines = drawn.map((line, i) => {
      const s = h.chart.addSeries(LineSeries, {
        title: line.name,
        color: LINE_COLORS[i % LINE_COLORS.length],
        lineWidth: 2,
        priceLineVisible: false,
        crosshairMarkerVisible: false,
        priceFormat: { type: "price", precision: digits, minMove: 10 ** -digits },
      });
      s.setData(line.data);
      return s;
    });
    const marks = markers(trades);
    h.markers.setMarkers(marks);
    h.chart.timeScale().fitContent();
    el.dataset.bars = String(bars.length);
    el.dataset.markers = String(marks.length);
    el.dataset.lines = String(drawn.length);
  }, [chart, trades, digits]);

  return (
    <div
      ref={container}
      data-testid="run-chart"
      className="min-h-96 w-full flex-1"
      role="img"
      aria-label="Price chart with trades and recorded lines"
    />
  );
}
