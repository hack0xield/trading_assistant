import {
  AreaSeries,
  CandlestickSeries,
  createChart,
  createSeriesMarkers,
  type IChartApi,
  type ISeriesApi,
  type ISeriesMarkersPluginApi,
  LineSeries,
  type SeriesMarker,
  type Time,
  type UTCTimestamp,
} from "lightweight-charts";
import { type Ref, useEffect, useImperativeHandle, useRef, useState } from "react";
import type { Chart, Trade } from "@/api/queries";
import { useT } from "@/lib/i18n";
import { crosshairTime, tickMark } from "@/lib/time";
import { elementDrawings } from "./elements";
import { type Equity, equityPoints, type Orders, orderSegments } from "./orders";
import { type Segment, SegmentsPrimitive } from "./primitives/segments";
import { DotsPrimitive, ZonePrimitive } from "./primitives/zone";
import { indexTime, type Range, TIMEFRAME_SECONDS } from "./range";
import { type ChartColors, candles, markers, tradeSegments } from "./series";

/** The ids `setVisible` takes: `buy`, `short`, `exit`, `sltp`, `orders`, `equity`, `drawdown`
 * and `element:<name>` (AC-38). */
/** What the run viewer can ask of the chart. */
export type RunChartHandle = {
  /** Replaces the drawn bars and everything on them; the visible time range stays. */
  setBars(chart: Chart, trades: Trade[]): void;
  /** Moves the view; the load that may follow is the caller's (`onVisibleRangeChange` is called). */
  setVisibleRange(range: Range): void;
  /** Hides or shows one legend item, a pane as a whole, without a request (AC-38). */
  setVisible(id: string, visible: boolean): void;
};

type Props = {
  chart: Chart;
  trades: Trade[];
  /** Limit and stop orders; they come after the chart, so they may be missing. */
  orders?: Orders;
  equity?: Equity;
  zone: string;
  digits: number;
  /** The view of the first draw: the whole period. */
  initialRange: Range;
  /** Called after each pan or zoom, and by `setVisibleRange`; `zoomed` is a change of the number of
   * visible bars. */
  onVisibleRangeChange?: (range: Range, zoomed: boolean) => void;
  handle?: Ref<RunChartHandle>;
};

type Handles = {
  chart: IChartApi;
  candles: ISeriesApi<"Candlestick">;
  markers: ISeriesMarkersPluginApi<Time>;
  connectors: SegmentsPrimitive;
  sltp: SegmentsPrimitive;
  orders: SegmentsPrimitive;
  elements: DrawnElement[];
  equity: ISeriesApi<"Line"> | null;
  drawdown: ISeriesApi<"Area"> | null;
  paneKey: string;
  marks: SeriesMarker<UTCTimestamp>[];
  tradeSegs: Segment[];
  orderSegs: Segment[];
  points: ReturnType<typeof equityPoints> | null;
  drawn: boolean;
};

type DrawnElement = {
  id: string;
  lines: ISeriesApi<"Line">[];
  prims: (ZonePrimitive | DotsPrimitive)[];
};

const PANE_HEIGHT = 110;

const markerId = (m: SeriesMarker<UTCTimestamp>) =>
  m.text === "buy" ? "buy" : m.text === "short" ? "short" : "exit";

/** `#rrggbb` as `rgba(…)`, for the area fill; other colour strings pass unchanged. */
function withAlpha(color: string, alpha: number): string {
  const m = /^#([0-9a-f]{2})([0-9a-f]{2})([0-9a-f]{2})$/i.exec(color);
  if (!m) return color;
  const [r, g, b] = [m[1], m[2], m[3]].map((h) => Number.parseInt(h as string, 16));
  return `rgba(${r}, ${g}, ${b}, ${alpha})`;
}

const VARS = ["buy", "short", "profit", "loss", "exit", "candle", "grid"] as const;

/** The colours of the active theme, from the CSS variables (AC-54, `DESIGN.md` Chart). */
export function readColors(): ChartColors {
  const style = getComputedStyle(document.documentElement);
  const v = (name: string) => style.getPropertyValue(`--${name}`).trim();
  const base = Object.fromEntries(VARS.map((n) => [n, v(n)])) as Record<
    (typeof VARS)[number],
    string
  >;
  return {
    ...base,
    foreground: v("foreground"),
    muted: v("muted-foreground"),
    surface: v("surface"),
    border: v("border"),
    elements: [1, 2, 3, 4, 5].map((i) => v(`element-${i}`)),
  };
}

/** Recomputes the colours when the `dark` class on `<html>` changes. */
function usePalette(): ChartColors {
  const [palette, setPalette] = useState(readColors);
  useEffect(() => {
    const observer = new MutationObserver(() => setPalette(readColors()));
    observer.observe(document.documentElement, { attributes: true, attributeFilter: ["class"] });
    return () => observer.disconnect();
  }, []);
  return palette;
}

const IGNORE_MS = 80;
/** A view up to this much wider than the whole period is rounding of bar times, not a zoom-out. */
const MAX_OVER_WHOLE = 1.02;
/** How long after a release or a wheel turn a range change still counts as the user's (kinetic scroll). */
const USER_MS = 1000;

/** Shows `range` (UTC seconds); without bars there is nothing to place yet, and the next load
 * applies it. */
function place(h: Handles | null, range: Range): void {
  if (!h) return;
  try {
    h.chart.timeScale().setVisibleRange({ from: range[0] as Time, to: range[1] as Time });
  } catch {
    // No bars yet.
  }
}

/** Candlesticks, trade markers and connectors, initial SL/TP and recorded lines of one run
 * (AC-27–AC-31, AC-54). Created once; data goes in with `setData`, never through React state
 * (skill `react-spa` rule 6). The counts it drew sit on the container (`data-*`) for e2e tests. */
export function RunChart({
  chart,
  trades,
  orders,
  equity,
  zone,
  digits,
  initialRange,
  onVisibleRangeChange,
  handle,
}: Props) {
  const t = useT();
  const container = useRef<HTMLDivElement | null>(null);
  const handles = useRef<Handles | null>(null);
  const palette = usePalette();
  const paletteRef = useRef(palette);
  paletteRef.current = palette;
  const onRange = useRef(onVisibleRangeChange);
  onRange.current = onVisibleRangeChange;
  const extra = useRef({ orders, equity });
  extra.current = { orders, equity };
  const hidden = useRef(new Set<string>());
  const [hover, setHover] = useState<{ text: string; x: number; y: number } | null>(null);
  const bars = useRef({ times: [] as number[], seconds: 60 });
  // The time range the user wants to see; restored after every reload (plan 1.7).
  const wanted = useRef<Range>(initialRange);
  const wholeRange = useRef<Range>(initialRange);
  wholeRange.current = initialRange;
  const lastWidth = useRef(0);
  const ignoreUntil = useRef(0);
  // When the user last pressed, released or wheeled on the chart (`Infinity` while pressed): a
  // range change without it is the layout's, not a pan or zoom, and the wanted range is put back.
  const touched = useRef(Number.NEGATIVE_INFINITY);

  useEffect(() => {
    const el = container.current;
    if (!el) return;
    const seconds = (time: Time) => (typeof time === "number" ? time : 0);
    // Registered before the chart's own observer, so it runs first: a resize keeps the time range
    // the user sees instead of keeping the bar width.
    const resized =
      typeof ResizeObserver === "undefined"
        ? null
        : new ResizeObserver(() => {
            ignoreUntil.current = performance.now() + IGNORE_MS;
            place(handles.current, wanted.current);
          });
    resized?.observe(el);
    const press = () => {
      touched.current = Number.POSITIVE_INFINITY;
    };
    const release = () => {
      touched.current = performance.now();
    };
    el.addEventListener("pointerdown", press);
    el.addEventListener("pointerup", release);
    el.addEventListener("pointercancel", release);
    el.addEventListener("wheel", release, { passive: true });
    const api = createChart(el, {
      autoSize: true,
      layout: { fontFamily: "'Geist Variable', system-ui, sans-serif", fontSize: 11 },
      timeScale: {
        timeVisible: true,
        tickMarkFormatter: (time: Time, kind: number) => tickMark(seconds(time), zone, kind),
      },
      localization: { timeFormatter: (time: Time) => crosshairTime(seconds(time), zone) },
    });
    const series = api.addSeries(CandlestickSeries, {
      priceFormat: { type: "price", precision: digits, minMove: 10 ** -digits },
      priceLineVisible: false,
    });
    const [connectors, sltp, orderLines] = [0, 1, 2].map(() => {
      const p = new SegmentsPrimitive();
      series.attachPrimitive(p);
      return p;
    }) as [SegmentsPrimitive, SegmentsPrimitive, SegmentsPrimitive];
    handles.current = {
      chart: api,
      candles: series,
      markers: createSeriesMarkers(series, []),
      connectors,
      sltp,
      orders: orderLines,
      elements: [],
      equity: null,
      drawdown: null,
      paneKey: "",
      marks: [],
      tradeSegs: [],
      orderSegs: [],
      points: null,
      drawn: false,
    };
    // The text of a `marker` element's ● under the crosshair (AC-33).
    api.subscribeCrosshairMove((param) => {
      const h = handles.current;
      const time = typeof param.time === "number" ? param.time : null;
      const texts =
        h && time !== null && param.point
          ? h.elements.flatMap((e) =>
              e.prims.flatMap((p) => (p instanceof DotsPrimitive ? p.textAt(time) : [])),
            )
          : [];
      const point = param.point;
      setHover((old) => {
        if (texts.length === 0 || !point) return old === null ? old : null;
        const text = texts.join(" · ");
        return old?.text === text && old.x === point.x && old.y === point.y
          ? old
          : { text, x: point.x, y: point.y };
      });
    });
    api.timeScale().subscribeVisibleLogicalRangeChange((logical) => {
      if (!logical) return;
      const width = logical.to - logical.from;
      const zoomed = lastWidth.current > 0 && Math.abs(width - lastWidth.current) > width * 0.01;
      lastWidth.current = width;
      if (performance.now() < ignoreUntil.current) return;
      if (performance.now() - touched.current > USER_MS) {
        ignoreUntil.current = performance.now() + IGNORE_MS;
        place(handles.current, wanted.current);
        return;
      }
      const { times, seconds: bs } = bars.current;
      // With no loaded bars the logical range has no times: keep the last requested range.
      if (times.length === 0) return;
      let range: Range = [indexTime(times, logical.from, bs), indexTime(times, logical.to, bs)];
      // The whole period is the widest view (AC-28): a wider one is put back to it.
      const [w0, w1] = wholeRange.current;
      if (range[1] - range[0] > (w1 - w0) * MAX_OVER_WHOLE) {
        range = [w0, w1];
        ignoreUntil.current = performance.now() + IGNORE_MS;
        place(handles.current, range);
      }
      wanted.current = range;
      onRange.current?.(range, zoomed);
    });
    return () => {
      resized?.disconnect();
      el.removeEventListener("pointerdown", press);
      el.removeEventListener("pointerup", release);
      el.removeEventListener("pointercancel", release);
      el.removeEventListener("wheel", release);
      handles.current = null;
      api.remove();
    };
  }, [zone, digits]);

  // Theme (AC-54): the chart's own colours; drawn things take them in the data effect.
  useEffect(() => {
    const h = handles.current;
    if (!h) return;
    h.chart.applyOptions({
      layout: { background: { color: palette.surface }, textColor: palette.muted },
      grid: { vertLines: { color: palette.grid }, horzLines: { color: palette.grid } },
      rightPriceScale: { borderColor: palette.border },
      timeScale: { borderColor: palette.border },
      crosshair: {
        vertLine: { color: palette.muted, labelBackgroundColor: palette.foreground },
        horzLine: { color: palette.muted, labelBackgroundColor: palette.foreground },
      },
    });
    h.candles.applyOptions({
      upColor: palette.surface,
      borderUpColor: palette.candle,
      wickUpColor: palette.candle,
      downColor: palette.candle,
      borderDownColor: palette.candle,
      wickDownColor: palette.candle,
    });
  }, [palette]);

  /** Puts the hidden set onto what is drawn; no data is loaded (AC-38). A pane with nothing shown
   * is removed, and added again with its data when shown. */
  const applyVisible = () => {
    const h = handles.current;
    if (!h) return;
    const hid = hidden.current;
    h.markers.setMarkers(h.marks.filter((m) => !hid.has(markerId(m))));
    h.connectors.setSegments(hid.has("exit") ? [] : h.tradeSegs.filter((s) => !s.dashed));
    h.sltp.setSegments(hid.has("sltp") ? [] : h.tradeSegs.filter((s) => s.dashed));
    h.orders.setSegments(hid.has("orders") ? [] : h.orderSegs);
    for (const e of h.elements) {
      const show = !hid.has(e.id);
      for (const l of e.lines) l.applyOptions({ visible: show });
      for (const p of e.prims) p.setVisible(show);
    }
    const pts = h.points;
    const wantEquity = pts !== null && pts.balance.length > 0 && !hid.has("equity");
    const wantDrawdown = pts !== null && pts.balance.length > 0 && !hid.has("drawdown");
    const key = `${wantEquity}${wantDrawdown}`;
    if (key !== h.paneKey) {
      if (h.equity) h.chart.removeSeries(h.equity);
      if (h.drawdown) h.chart.removeSeries(h.drawdown);
      h.equity = null;
      h.drawdown = null;
      const colors = paletteRef.current;
      let pane = 1;
      if (wantEquity) {
        h.equity = h.chart.addSeries(
          LineSeries,
          {
            color: colors.foreground,
            lineWidth: 1,
            lineType: 1,
            priceLineVisible: false,
            crosshairMarkerVisible: false,
            title: t("pane_equity"),
            priceFormat: { type: "price", precision: 2, minMove: 0.01 },
          },
          pane++,
        );
      }
      if (wantDrawdown) {
        h.drawdown = h.chart.addSeries(
          AreaSeries,
          {
            lineColor: colors.loss,
            topColor: withAlpha(colors.loss, 0.18),
            bottomColor: withAlpha(colors.loss, 0.18),
            invertFilledArea: true,
            lineWidth: 1,
            lineType: 1,
            priceLineVisible: false,
            crosshairMarkerVisible: false,
            title: t("pane_drawdown"),
            priceFormat: { type: "price", precision: 2, minMove: 0.01 },
          },
          pane,
        );
      }
      h.paneKey = key;
      const panes = h.chart.panes();
      for (let i = 1; i < panes.length; i++) panes[i]?.setHeight(PANE_HEIGHT);
    }
    // A theme switch recolours the panes in place; the other drawings are redrawn with the palette.
    const colors = paletteRef.current;
    h.equity?.applyOptions({ color: colors.foreground });
    h.drawdown?.applyOptions({
      lineColor: colors.loss,
      topColor: withAlpha(colors.loss, 0.18),
      bottomColor: withAlpha(colors.loss, 0.18),
    });
    if (pts) {
      h.equity?.setData(pts.balance);
      h.drawdown?.setData(pts.drawdown);
    }
    const el = container.current;
    if (el) el.dataset.hidden = [...hid].sort().join(",");
  };

  const draw = (data: Chart, tradeRows: Trade[], colors: ChartColors) => {
    const h = handles.current;
    const el = container.current;
    if (!h || !el) return;
    bars.current = { times: data.bars.time, seconds: TIMEFRAME_SECONDS[data.timeframe] ?? 60 };
    const candleData = candles(data);
    h.candles.setData(candleData);
    for (const e of h.elements) {
      for (const l of e.lines) h.chart.removeSeries(l);
      for (const p of e.prims) h.candles.detachPrimitive(p);
    }
    const end = data.bars.time[data.bars.time.length - 1] ?? data.from;
    const price = { type: "price", precision: digits, minMove: 10 ** -digits } as const;
    const counts = { line: 0, zone: 0, dots: 0 };
    h.elements = data.elements.map((element, i) => {
      const drawn: DrawnElement = { id: `element:${element.name}`, lines: [], prims: [] };
      for (const d of elementDrawings(element, i, colors, end)) {
        if (d.type === "line") {
          const s = h.chart.addSeries(LineSeries, {
            ...d.options,
            title: d.options.lineStyle === 0 ? element.name : "",
            priceLineVisible: false,
            lastValueVisible: false,
            crosshairMarkerVisible: false,
            priceFormat: price,
          });
          s.setData(d.data);
          drawn.lines.push(s);
          counts.line += 1;
        } else {
          const p =
            d.type === "zone"
              ? new ZonePrimitive(d.rects, d.color, d.dashed)
              : new DotsPrimitive(d.dots, d.color, d.hollow);
          h.candles.attachPrimitive(p);
          drawn.prims.push(p);
          counts[d.type] += 1;
        }
      }
      return drawn;
    });
    h.marks = markers(tradeRows, data, colors);
    h.tradeSegs = tradeSegments(tradeRows, data, colors);
    const { orders: orderRows, equity: equityRows } = extra.current;
    h.orderSegs = orderRows ? orderSegments(orderRows, data, colors, digits) : [];
    h.points = equityRows ? equityPoints(equityRows, data) : null;
    applyVisible();
    // The same time range, whatever the new timeframe's bar count (plan 1.7).
    ignoreUntil.current = performance.now() + IGNORE_MS;
    place(handles.current, wanted.current);
    if (!h.drawn) requestAnimationFrame(() => place(handles.current, wanted.current));
    const logical = h.chart.timeScale().getVisibleLogicalRange?.();
    if (logical) lastWidth.current = logical.to - logical.from;
    h.drawn = true;
    el.dataset.bars = String(candleData.length);
    el.dataset.markers = String(h.marks.length);
    el.dataset.lines = String(counts.line);
    el.dataset.zones = String(counts.zone);
    el.dataset.dots = String(counts.dots);
    el.dataset.orders = String(h.orderSegs.length);
    el.dataset.equity = String(h.points?.balance.length ?? 0);
    el.dataset.timeframe = data.timeframe;
  };

  // `draw` reads only refs and its arguments; a new chart object (zone, digits) needs a redraw.
  // biome-ignore lint/correctness/useExhaustiveDependencies: see above
  useEffect(() => {
    draw(chart, trades, palette);
  }, [chart, trades, orders, equity, palette, digits, zone]);

  // The pane titles are options of their series: a language switch changes them in place (AC-18).
  useEffect(() => {
    const h = handles.current;
    h?.equity?.applyOptions({ title: t("pane_equity") });
    h?.drawdown?.applyOptions({ title: t("pane_drawdown") });
  }, [t]);

  useImperativeHandle(handle, () => ({
    setBars: (data, tradeRows) => draw(data, tradeRows, paletteRef.current),
    setVisibleRange: (range) => {
      wanted.current = range;
      ignoreUntil.current = performance.now() + IGNORE_MS;
      place(handles.current, range);
      onRange.current?.(range, true);
    },
    setVisible: (id, visible) => {
      if (visible) hidden.current.delete(id);
      else hidden.current.add(id);
      applyVisible();
    },
  }));

  return (
    <div className="relative min-h-96 w-full flex-1">
      <div
        ref={container}
        data-testid="run-chart"
        className="absolute inset-0"
        role="img"
        aria-label={t("chart_label")}
      />
      {hover && (
        <div
          role="tooltip"
          className="pointer-events-none absolute z-10 max-w-64 rounded-md border bg-surface px-2 py-1 text-xs break-words shadow-none"
          style={{ left: hover.x + 12, top: hover.y + 12 }}
        >
          {hover.text}
        </div>
      )}
    </div>
  );
}
