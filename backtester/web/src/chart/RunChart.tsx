import {
  AreaSeries,
  type AutoscaleInfo,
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
import {
  type Ref,
  useCallback,
  useEffect,
  useImperativeHandle,
  useLayoutEffect,
  useRef,
  useState,
} from "react";
import type { Chart, Trade } from "@/api/queries";
import { useT } from "@/lib/i18n";
import { crosshairTime, tickMark } from "@/lib/time";
import { type Drawing, type Element, elementDrawings } from "./elements";
import { type Equity, equityPoints, type Orders, orderSegments } from "./orders";
import { type Segment, SegmentsPrimitive } from "./primitives/segments";
import { DotsPrimitive, ZonePrimitive } from "./primitives/zone";
import {
  indexTime,
  jumpRange,
  type Range,
  requestRange,
  type Target,
  TIMEFRAME_SECONDS,
} from "./range";
import {
  autoRange,
  clampFactor,
  clampPan,
  formatFactor,
  type PriceRange,
  type PriceSpan,
  priceFactor,
} from "./scale";
import { type ChartColors, candles, markers, tradeSegments } from "./series";
import { type BarTrades, barTooltipLines, firstTrade, tradesByBar } from "./trades";
import { type Bars, barView, timeIndex, ViewTracker } from "./view";

/** The ids `setVisible` takes: `buy`, `short`, `exit`, `sltp`, `orders`, `equity`, `drawdown`
 * and `element:<name>` (AC-38). */
/** What the run viewer can ask of the chart. */
export type RunChartHandle = {
  /** Replaces the drawn bars and everything on them; the visible time range stays. */
  setBars(chart: Chart, trades: Trade[]): void;
  /** Whole run, − or +: shows `range` once, on the bars of the answer to `requestRange(range)`
   * (B6-one-paint AC-6, D-2). It drops a waiting jump or view change (AC-8) and returns that range
   * for the caller to load; until the draw of the chart whose `from`/`to` equal it, the view, bars
   * and price scale stay. When the drawn chart is that answer, it moves the view now. It returns
   * null, moving nothing, when `range` is the view shown (AC-11). `resetPrice` turns the price
   * auto-scale on when the view moves, and at once when it doesn't (Whole run, `B2-run-viewer`
   * AC-85); − and + keep a manual price scale (AC-86). */
  view(range: Range, opts?: { resetPrice?: boolean }): Range | null;
  /** Shows `target` counted along the bars of the answer to `jumpRange(target)`, once
   * (B6-one-paint AC-1, AC-2, D-1). It returns that range for the caller to load and keeps the
   * view and price scale until the draw of the chart whose `from`/`to` equal it places the jump.
   * When the drawn chart is that answer, it moves the view now and returns null (AC-4). The target
   * the view shows unmoved since it was placed does nothing (B6-chart-jumps AC-13). */
  jump(target: Target): Range | null;
  /** Turns the price auto-scale back on (Auto, AC-85). */
  autoScale(): void;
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
  /** The run's first bar's open to its last bar's close (`runSpan`): a jump's view ends there
   * (B6-chart-jumps AC-6). */
  runBars: Range;
  /** Called after each pan or zoom, and when a jump or view change lands; `zoomed` is a change of
   * the number of visible bars. */
  onVisibleRangeChange?: (range: Range, zoomed: boolean) => void;
  /** Called when the price scale's mode or factor (AC-83, AC-84) changes as shown, after a pointer
   * move or release, a wheel, a double click or a range change. */
  onPriceScaleChange?: (state: PriceState) => void;
  /** Called when a jump is placed, right before `onVisibleRangeChange` with the same view: any
   * other range change while a jump waits is one that dropped it (AC-11). */
  onJumped?: (view: Range) => void;
  /** Called when a Whole run, − or + lands, right before `onVisibleRangeChange` with its view; as
   * with `onJumped`, any other range change while it waits is one that dropped it (AC-8). */
  onViewed?: (view: Range) => void;
  /** Called with the index in `trades` of the trade on the first line of a clicked bar's tooltip;
   * not called when it lists no trade (B6-table-navigation AC-14, AC-21). A drag is no click. */
  onTradeClick?: (index: number) => void;
  handle?: Ref<RunChartHandle>;
};

const sameTarget = (a: Target, b: Target) => a.from === b.from && a.to === b.to && a.pad === b.pad;
/** Views that differ by less than half a second at each end, the same view in whole seconds. */
const sameView = (a: Range, b: Range) => Math.abs(a[0] - b[0]) < 0.5 && Math.abs(a[1] - b[1]) < 0.5;

/** The price scale as the header shows it: auto-scale, or manual with the factor of AC-84. */
export type PriceState = { auto: boolean; factor: number };

/** The limits of the factor of AC-84 a price-axis drag is held between (AC-87, D-6). */
const MIN_PRICE_FACTOR = 0.25;
const MAX_PRICE_FACTOR = 10;

/** What the price auto-scale fits (AC-79), kept until the visible bars or the drawings change
 * (plan 1.7): `auto` over the candles and every element's drawings, shown or hidden, and `candles`
 * over the candles alone (AC-88). */
type Fit = {
  bars: Chart["bars"] | null;
  drawings: Drawing[];
  version: number;
  logical: { from: number; to: number } | null;
  from: number;
  to: number;
  fitted: number;
  auto: PriceRange | null;
  candles: PriceRange | null;
  info: AutoscaleInfo | null;
};

/** `f` brought up to date with the bars the library counts as visible: those at least partly in
 * the visible logical range. It allocates only when they or the drawings changed. */
function refit(f: Fit, bars: Bars): Fit {
  const { times, seconds } = bars;
  if (!f.bars || !f.logical || times.length === 0) {
    f.auto = null;
    f.candles = null;
    f.info = null;
    return f;
  }
  const from = indexTime(times, Math.floor(f.logical.from), seconds);
  const to = indexTime(times, Math.ceil(f.logical.to), seconds);
  if (from !== f.from || to !== f.to || f.fitted !== f.version) {
    f.auto = autoRange(f.bars, f.drawings, from, to);
    f.candles = autoRange(f.bars, [], from, to);
    f.info = f.auto ? { priceRange: { minValue: f.auto.min, maxValue: f.auto.max } } : null;
    f.from = from;
    f.to = to;
    f.fitted = f.version;
  }
  return f;
}

const span = (r: PriceRange): PriceSpan => ({ from: r.min, to: r.max });

type Handles = {
  chart: IChartApi;
  candles: ISeriesApi<"Candlestick">;
  markers: ISeriesMarkersPluginApi<Time>;
  connectors: SegmentsPrimitive;
  sltp: SegmentsPrimitive;
  orders: SegmentsPrimitive;
  elements: DrawnElement[];
  /** The drawn chart's elements, for the marker tooltip (AC-90). */
  source: Element[];
  equity: ISeriesApi<"Line"> | null;
  drawdown: ISeriesApi<"Area"> | null;
  paneKey: string;
  marks: SeriesMarker<UTCTimestamp>[];
  /** The drawn trades and the trade indexes per bar, for the tooltip (AC-5). */
  trades: Trade[];
  byBar: Map<number, BarTrades>;
  tradeSegs: Segment[];
  orderSegs: Segment[];
  points: ReturnType<typeof equityPoints> | null;
  drawn: boolean;
  /** The price axis width held as its minimum (`holdAxisWidth`). */
  axisWidth: number;
};

type DrawnElement = {
  id: string;
  lines: ISeriesApi<"Line">[];
  prims: (ZonePrimitive | DotsPrimitive)[];
};

const PANE_HEIGHT = 110;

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

/** The lowest bar spacing in px: every view the AC-9 rule allows (about 6,667 bars, 20,000 over
 * the view and one width either side) fits in the 260 px plot of a 360 px wide screen, so a
 * placed view is shown exactly; the library's default 0.5 px narrows a wider one, keeping its
 * right end (founder, 2026-12-12). */
const MIN_BAR_SPACING = 0.03;

/** Shows `range` (UTC seconds) as the logical range of the drawn `bars`, exactly: the library's
 * `setVisibleRange` rounds both ends to whole bars. Without bars there is nothing to place yet,
 * and the next load applies it. */
function place(h: Handles | null, view: ViewTracker, bars: Bars, range: Range): void {
  const { times, seconds } = bars;
  if (!h || times.length === 0) return;
  view.programmatic(() =>
    h.chart.timeScale().setVisibleLogicalRange({
      from: timeIndex(times, range[0], seconds),
      to: timeIndex(times, range[1], seconds),
    }),
  );
}

/** Holds the price axis at least as wide as it is drawn now: it widens for a longer label but never
 * narrows again. The time range is kept on a resize, so a narrower axis after a reload or zoom
 * would spread the same range over a wider plot and slide the bars under a still pointer (D-10).
 * Run by every probe, so each drawn width is held: before a range change or a redraw is painted,
 * and after the frame of a pane toggle, a wheel or a drag. */
function holdAxisWidth(h: Handles | null): void {
  const width = h?.chart.priceScale("right").width() ?? 0;
  if (!h || width <= h.axisWidth) return;
  h.axisWidth = width;
  h.chart.applyOptions({ rightPriceScale: { minimumWidth: width } });
}

/** Publishes what the library shows, read from it and not from React state, for the e2e tests:
 * `data-from`/`data-to` (visible time range), `data-price-from`/`data-price-to`/`data-autoscale`
 * (right price scale), `data-line-points` (line points in the visible range, in total and per
 * element in `data-element-drawn`) and `data-painted-zones`/`data-painted-dots`. */
function publish(h: Handles, el: HTMLElement): void {
  const range = h.chart.timeScale().getVisibleRange();
  if (range) {
    el.dataset.from = String(range.from);
    el.dataset.to = String(range.to);
  }
  const price = h.chart.priceScale("right").getVisibleRange();
  if (price) {
    el.dataset.priceFrom = String(price.from);
    el.dataset.priceTo = String(price.to);
  }
  el.dataset.autoscale = String(h.chart.priceScale("right").options().autoScale);
  let points = 0;
  let zones = 0;
  let dots = 0;
  const per: Record<string, number> = {};
  for (const e of h.elements) {
    // What is drawn for the element: the line segments that cross the visible range and the
    // zones inside the pane; `points` counts only the points inside the range.
    let n = 0;
    for (const l of e.lines) {
      let prev: number | null = null;
      for (const d of l.data()) {
        const time = d.time as number;
        if (!("value" in d)) {
          prev = null;
          continue;
        }
        if (range && time >= (range.from as number) && time <= (range.to as number)) points++;
        if (
          range &&
          prev !== null &&
          prev <= (range.to as number) &&
          time >= (range.from as number)
        )
          n++;
        prev = time;
      }
    }
    for (const p of e.prims) {
      if (p instanceof ZonePrimitive) zones += p.painted;
      else dots += p.painted;
      n += p instanceof ZonePrimitive ? p.painted : 0;
    }
    per[e.id] = n;
  }
  el.dataset.linePoints = String(points);
  el.dataset.paintedZones = String(zones);
  el.dataset.paintedDots = String(dots);
  el.dataset.elementDrawn = JSON.stringify(per);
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
  runBars,
  onVisibleRangeChange,
  onPriceScaleChange,
  onJumped,
  onViewed,
  onTradeClick,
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
  const onJump = useRef(onJumped);
  onJump.current = onJumped;
  const onView = useRef(onViewed);
  onView.current = onViewed;
  const onClickTrade = useRef(onTradeClick);
  onClickTrade.current = onTradeClick;
  // The `from`/`to` of the drawn chart: a waiting jump lands only on the answer to its own range.
  const drawnRange = useRef<Range | null>(null);
  const extra = useRef({ orders, equity });
  extra.current = { orders, equity };
  const hidden = useRef(new Set<string>());
  const [hover, setHover] = useState<{ text: string; x: number; y: number } | null>(null);
  const tip = useRef<HTMLDivElement>(null);
  // Right of the crosshair, or left of it where the tooltip would leave the chart (6.11, AC-14).
  useLayoutEffect(() => {
    const el = tip.current;
    const box = el?.parentElement;
    if (!el || !box || !hover) return;
    const width = el.offsetWidth;
    const right = hover.x + 12;
    const left = right + width > box.clientWidth ? Math.max(0, hover.x - 12 - width) : right;
    el.style.left = `${left}px`;
  }, [hover]);
  const tRef = useRef(t);
  tRef.current = t;
  const bars = useRef<Bars>({ times: [], seconds: 60 });
  // The time range the user wants to see, restored after every reload (plan 1.7), and whether a
  // range change is the user's (plan 1.4).
  const view = useRef(new ViewTracker(initialRange));
  view.current.whole = initialRange;
  const runSpan = useRef(runBars);
  runSpan.current = runBars;
  // What the price auto-scale fits (AC-79): the drawn bars and every element's drawings, shown or
  // hidden, over the visible logical range; the answer is kept until one of them changes (1.7).
  const fit = useRef<Fit>({
    bars: null,
    drawings: [],
    version: 0,
    logical: null,
    from: Number.NaN,
    to: Number.NaN,
    fitted: -1,
    auto: null,
    candles: null,
    info: null,
  });
  const onPrice = useRef(onPriceScaleChange);
  onPrice.current = onPriceScaleChange;
  // The price state last reported, as shown: `auto` or the formatted factor.
  const shownPrice = useRef("auto");

  /** Reports the price scale's state when what the header shows of it changed. */
  const reportPrice = useCallback(() => {
    const h = handles.current;
    if (!h) return;
    const scale = h.chart.priceScale("right");
    const auto = scale.options().autoScale;
    let factor = 1;
    if (!auto) {
      const visible = scale.getVisibleRange();
      const fitted = refit(fit.current, bars.current).auto;
      if (visible && fitted) factor = priceFactor(span(fitted), visible);
    }
    const shown = auto ? "auto" : formatFactor(factor);
    if (shown === shownPrice.current) return;
    shownPrice.current = shown;
    onPrice.current?.({ auto, factor });
  }, []);

  // What a redraw drew (`data-bars`, `data-timeframe`…), published with the visible range in the
  // frame the library paints them, never before it (B6-one-paint AC-15).
  const staged = useRef<Record<string, string>>({});
  const frame = useRef(0);
  const publishFrame = useCallback(() => {
    frame.current = 0;
    const h = handles.current;
    const el = container.current;
    if (!h || !el) return;
    Object.assign(el.dataset, staged.current);
    staged.current = {};
    try {
      publish(h, el);
      // The visible candles' lowest low and highest high, which a vertical drag keeps (AC-88).
      const candles = refit(fit.current, bars.current).candles;
      el.dataset.lowHigh = candles ? `${candles.min},${candles.max}` : "";
    } catch {
      // A chart double without these reads (the unit tests') has nothing more to publish.
    }
  }, []);
  /** Holds the axis width now and publishes what the library shows in a frame requested after
   * every change of this task: the library applies a placed range only when it paints, in a
   * frame it requested earlier, so the range read then is the one painted. */
  const probe = useCallback(() => {
    const h = handles.current;
    if (!h) return;
    try {
      holdAxisWidth(h);
    } catch {
      // A chart double without a price scale width (the unit tests') holds nothing.
    }
    cancelAnimationFrame(frame.current);
    frame.current = requestAnimationFrame(publishFrame);
  }, [publishFrame]);

  // A layout effect, as the draw below: the chart exists before the first draw runs.
  useLayoutEffect(() => {
    const el = container.current;
    if (!el) return;
    const seconds = (time: Time) => (typeof time === "number" ? time : 0);
    // Registered before the chart's own observer, so it runs first: a resize keeps the time range
    // the user sees instead of keeping the bar width.
    const resized =
      typeof ResizeObserver === "undefined"
        ? null
        : new ResizeObserver(() =>
            place(handles.current, view.current, bars.current, view.current.wanted),
          );
    resized?.observe(el);
    // In the capture phase, so the input is marked before the library's own handlers on the
    // canvas move the view: else the first wheel after a pause looks like the layout's.
    const mark = () => view.current.input();
    const drag = (e: PointerEvent) => {
      if (e.buttons !== 0) view.current.input();
    };
    const later = () =>
      requestAnimationFrame(() => {
        probe();
        reportPrice();
      });
    const capture = { capture: true, passive: true } as const;
    // Runs on every layout pass: it allocates only when the visible bars or the drawings change.
    const autoscale = (): AutoscaleInfo | null => refit(fit.current, bars.current).info;
    // A drag that started on this chart; the library follows it on the whole document.
    let pressed = false;
    const press = () => {
      pressed = true;
    };
    // The limits of a manual price scale (AC-87, AC-88), put back after each of the library's own
    // moves of a drag: it handles a pressed move in a `mousemove` or `touchmove` listener on
    // `<html>`, so these listeners on the document run after it, before the next paint. The
    // library computes each move from the drag's start, so a held limit doesn't drift (plan 1.6).
    const limit = () => {
      const h = handles.current;
      if (!pressed || !h) return;
      const scale = h.chart.priceScale("right");
      const options = scale.options();
      const visible = scale.getVisibleRange();
      if (options.autoScale || !visible) return;
      const f = refit(fit.current, bars.current);
      let next = f.auto
        ? clampFactor(visible, span(f.auto), MIN_PRICE_FACTOR, MAX_PRICE_FACTOR)
        : visible;
      next = clampPan(next, f.candles, options.scaleMargins) ?? next;
      if (next !== visible) scale.setVisibleRange(next);
      reportPrice();
      later();
    };
    const release = () => {
      if (!pressed) return;
      pressed = false;
      reportPrice();
    };
    const doc = el.ownerDocument;
    el.addEventListener("wheel", mark, capture);
    el.addEventListener("pointermove", drag, capture);
    el.addEventListener("touchmove", mark, capture);
    el.addEventListener("pointerdown", press, capture);
    el.addEventListener("pointermove", later);
    el.addEventListener("wheel", later, { passive: true });
    el.addEventListener("dblclick", later);
    doc.addEventListener("mousemove", limit);
    doc.addEventListener("touchmove", limit, { passive: true });
    doc.addEventListener("pointerup", release);
    doc.addEventListener("pointercancel", release);
    const api = createChart(el, {
      autoSize: true,
      layout: { fontFamily: "'Geist Variable', system-ui, sans-serif", fontSize: 11 },
      timeScale: {
        timeVisible: true,
        minBarSpacing: MIN_BAR_SPACING,
        // A price axis that gets wider or narrower keeps the time range, not the bar width (R0.3).
        lockVisibleTimeRangeOnResize: true,
        tickMarkFormatter: (time: Time, kind: number) => tickMark(seconds(time), zone, kind),
      },
      localization: { timeFormatter: (time: Time) => crosshairTime(seconds(time), zone) },
    });
    const series = api.addSeries(CandlestickSeries, {
      priceFormat: { type: "price", precision: digits, minMove: 10 ** -digits },
      priceLineVisible: false,
      autoscaleInfoProvider: autoscale,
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
      source: [],
      equity: null,
      drawdown: null,
      paneKey: "",
      marks: [],
      trades: [],
      byBar: new Map(),
      tradeSegs: [],
      orderSegs: [],
      points: null,
      drawn: false,
      axisWidth: 0,
    };
    // The crosshair bar's trade lines, then a line per shown `marker` element (AC-5, AC-7, AC-90).
    api.subscribeCrosshairMove((param) => {
      const h = handles.current;
      const time = typeof param.time === "number" ? param.time : null;
      if (container.current)
        container.current.dataset.crosshair = time === null ? "" : String(time);
      const tr = tRef.current;
      const lines =
        h && time !== null && param.point
          ? barTooltipLines(h.trades, h.byBar, h.source, hidden.current, time, zone, digits, {
              buy: tr("tooltip_buy"),
              short: tr("tooltip_short"),
              pts: tr("pts_word"),
              more: tr("tooltip_more"),
              final: tr("tooltip_final"),
            })
          : [];
      const point = param.point;
      setHover((old) => {
        if (lines.length === 0 || !point) return old === null ? old : null;
        const text = lines.join("\n");
        return old?.text === text && old.x === point.x && old.y === point.y
          ? old
          : { text, x: point.x, y: point.y };
      });
    });
    api.subscribeClick((param) => {
      const h = handles.current;
      if (!h || typeof param.time !== "number") return;
      const index = firstTrade(h.trades, h.byBar, hidden.current, param.time);
      if (index === null) return;
      // Selecting a trade drops a waiting jump or view change, as a pan does; a bar with no trade
      // keeps it (B6-table-navigation AC-27, AC-28, B6-one-paint AC-8). The view doesn't move, so
      // a placed jump stays placed (B6-chart-jumps AC-13).
      view.current.pending = null;
      view.current.change = null;
      onClickTrade.current?.(index);
    });
    api.timeScale().subscribeVisibleLogicalRangeChange((logical) => {
      fit.current.logical = logical;
      probe();
      reportPrice();
      const v = view.current;
      const waited = v.pending !== null || v.change !== null;
      const change = v.onLogical(logical, bars.current);
      if (change === null) {
        // A pan or zoom on drawn bars with none dropped what waited but has no times (6.16): the
        // wanted view stays, and the viewer still forgets it, so its answer is never drawn
        // (B6-one-paint AC-12, AC-13).
        if (waited && v.pending === null && v.change === null) onRange.current?.(v.wanted, false);
        return;
      }
      if ("place" in change) {
        place(handles.current, view.current, bars.current, change.place);
        return;
      }
      // The whole period is the widest view (AC-67): a wider one is put back to it.
      if (change.clamped) place(handles.current, view.current, bars.current, change.user);
      onRange.current?.(change.user, change.zoomed);
    });
    return () => {
      resized?.disconnect();
      el.removeEventListener("wheel", mark, capture);
      el.removeEventListener("pointermove", drag, capture);
      el.removeEventListener("touchmove", mark, capture);
      el.removeEventListener("pointerdown", press, capture);
      el.removeEventListener("pointermove", later);
      el.removeEventListener("wheel", later);
      el.removeEventListener("dblclick", later);
      doc.removeEventListener("mousemove", limit);
      doc.removeEventListener("touchmove", limit);
      doc.removeEventListener("pointerup", release);
      doc.removeEventListener("pointercancel", release);
      cancelAnimationFrame(frame.current);
      handles.current = null;
      api.remove();
    };
  }, [zone, digits, probe, reportPrice]);

  // Theme (AC-54): the chart's own colours; drawn things take them in the data effect.
  useLayoutEffect(() => {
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
  const applyVisible = () => view.current.programmatic(showHidden);
  const showHidden = () => {
    const h = handles.current;
    if (!h) return;
    const hid = hidden.current;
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
    // Last: the markers plugin keeps each marker as an index on the shared time scale and
    // re-reads it only when the candles change, so the panes' series must hold their final
    // points first; otherwise points of the previous load move the markers by as many bars.
    h.markers.setMarkers(h.marks.filter((m) => !hid.has(m.id ?? "")));
    const el = container.current;
    if (el) el.dataset.hidden = [...hid].sort().join(",");
    requestAnimationFrame(probe);
  };

  /** Whether the drawn chart is the answer to `range` (Constraint 1.2: it echoes the asked range). */
  const drawnIs = (range: Range) => {
    const have = drawnRange.current;
    return have !== null && have[0] === range[0] && have[1] === range[1];
  };
  /** Makes `target`'s view on the drawn bars the wanted one and the placed jump; returns it. */
  const settle = (target: Target): Range => {
    const v = view.current;
    const { times, seconds } = bars.current;
    v.wanted = barView(times, seconds, target, runSpan.current);
    v.placed = target;
    v.pending = null;
    return v.wanted;
  };
  /** Turns price auto-scale on (AC-9) and reports a placed jump's view, both callbacks at once
   * so React batches them (plan 1.3). */
  const announce = (range: Range) => {
    handles.current?.chart.priceScale("right").setAutoScale(true);
    onJump.current?.(range);
    onRange.current?.(range, true);
    reportPrice();
  };
  /** Makes the waiting view change's view the wanted one when the drawn chart is its answer;
   * returns it, or null when nothing lands. */
  const settleChange = () => {
    const v = view.current;
    const c = v.change;
    if (!c || !drawnIs(c.asked)) return null;
    v.change = null;
    v.wanted = c.view;
    return c;
  };
  /** Reports a landed view change, with the price scale of AC-85 or AC-86 (B6-one-paint AC-6). */
  const announceChange = (c: { view: Range; resetPrice: boolean }) => {
    if (c.resetPrice) handles.current?.chart.priceScale("right").setAutoScale(true);
    onView.current?.(c.view);
    onRange.current?.(c.view, true);
    reportPrice();
  };

  const draw = (data: Chart, tradeRows: Trade[], colors: ChartColors) =>
    view.current.programmatic(() => redraw(data, tradeRows, colors));
  const redraw = (data: Chart, tradeRows: Trade[], colors: ChartColors) => {
    const h = handles.current;
    const el = container.current;
    if (!h || !el) return;
    bars.current = { times: data.bars.time, seconds: TIMEFRAME_SECONDS[data.timeframe] ?? 60 };
    drawnRange.current = [data.from, data.to];
    const candleData = candles(data);
    h.candles.setData(candleData);
    for (const e of h.elements) {
      for (const l of e.lines) h.chart.removeSeries(l);
      for (const p of e.prims) h.candles.detachPrimitive(p);
    }
    const first = data.bars.time[0] ?? data.from;
    const end = data.bars.time[data.bars.time.length - 1] ?? first;
    const price = { type: "price", precision: digits, minMove: 10 ** -digits } as const;
    const counts = { line: 0, zone: 0, dots: 0 };
    const drawings: Drawing[] = [];
    h.source = data.elements;
    h.elements = data.elements.map((element, i) => {
      const drawn: DrawnElement = { id: `element:${element.name}`, lines: [], prims: [] };
      for (const d of elementDrawings(element, i, colors, first, end)) {
        drawings.push(d);
        if (d.type === "line") {
          const s = h.chart.addSeries(LineSeries, {
            ...d.options,
            title: d.options.lineStyle === 0 ? element.name : "",
            priceLineVisible: false,
            lastValueVisible: false,
            crosshairMarkerVisible: false,
            priceFormat: price,
            // The candles' auto-scale counts every element (AC-79); a hidden line changes nothing.
            autoscaleInfoProvider: () => null,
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
          p.onProject = probe;
          drawn.prims.push(p);
          counts[d.type] += 1;
        }
      }
      return drawn;
    });
    h.marks = markers(tradeRows, data, colors);
    h.trades = tradeRows;
    h.byBar = tradesByBar(tradeRows, data);
    h.tradeSegs = tradeSegments(tradeRows, data, colors);
    const { orders: orderRows, equity: equityRows } = extra.current;
    h.orderSegs = orderRows ? orderSegments(orderRows, data, colors, digits) : [];
    h.points = equityRows ? equityPoints(equityRows, data) : null;
    applyVisible();
    // A waiting jump lands on the answer to its own range only, in this same task, so the new bars
    // and its view are painted together (B6-one-paint AC-2, AC-15); a failed load draws nothing,
    // so the jump waits for the answer to Retry (B6-chart-jumps AC-12).
    const waiting = view.current.pending;
    const jumped = waiting && drawnIs(jumpRange(waiting)) ? settle(waiting) : null;
    // A waiting Whole run, − or + lands the same way (B6-one-paint AC-6, D-2).
    const changed = settleChange();
    // The same time range, whatever the new timeframe's bar count (plan 1.7).
    place(h, view.current, bars.current, view.current.wanted);
    if (!h.drawn)
      requestAnimationFrame(() =>
        place(handles.current, view.current, bars.current, view.current.wanted),
      );
    view.current.measure(h.chart.timeScale().getVisibleLogicalRange?.() ?? null);
    h.drawn = true;
    const f = fit.current;
    f.bars = data.bars;
    f.drawings = drawings;
    f.version += 1;
    Object.assign(staged.current, {
      bars: String(candleData.length),
      markers: String(h.marks.length),
      lines: String(counts.line),
      zones: String(counts.zone),
      dots: String(counts.dots),
      orders: String(h.orderSegs.length),
      equity: String(h.points?.balance.length ?? 0),
      timeframe: data.timeframe,
    });
    probe();
    if (jumped) announce(jumped);
    if (changed) announceChange(changed);
  };

  // `draw` reads only refs and its arguments; a new chart object (zone, digits) needs a redraw.
  // A layout effect: the new bars, the view placed on them and the header that names their
  // timeframe change before the same paint (B6-one-paint D-3, AC-15).
  // biome-ignore lint/correctness/useExhaustiveDependencies: see above
  useLayoutEffect(() => {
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
    view: (range, opts) => {
      const v = view.current;
      const resetPrice = opts?.resetPrice === true;
      // It drops a waiting jump or view change (B6-one-paint AC-8).
      v.pending = null;
      v.change = null;
      if (sameView(range, v.wanted)) {
        // The view shown: nothing moves or loads, but Whole run still turns auto-scale on (AC-11).
        if (resetPrice) {
          handles.current?.chart.priceScale("right").setAutoScale(true);
          reportPrice();
        }
        return null;
      }
      v.placed = null;
      const asked = requestRange(range);
      v.change = { view: range, asked, resetPrice };
      const now = settleChange();
      if (now) {
        place(handles.current, v, bars.current, now.view);
        announceChange(now);
      }
      return asked;
    },
    jump: (target) => {
      const v = view.current;
      // Another jump drops a waiting one, and a waiting view change (AC-11, B6-one-paint AC-8);
      // the one the view shows unmoved needs nothing.
      v.pending = null;
      v.change = null;
      if (v.placed && sameTarget(v.placed, target)) return null;
      const asked = jumpRange(target);
      if (!drawnIs(asked)) {
        v.pending = target;
        return asked;
      }
      // Its answer is drawn but holds no bars: there is nothing to count the view along.
      if (bars.current.times.length === 0) return null;
      const range = settle(target);
      place(handles.current, v, bars.current, range);
      announce(range);
      return null;
    },
    autoScale: () => {
      handles.current?.chart.priceScale("right").setAutoScale(true);
      reportPrice();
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
          className="pointer-events-none absolute z-10 w-max max-w-[min(30rem,calc(100%-2rem))] rounded-md border bg-surface px-2 py-1 text-xs break-words whitespace-pre-line shadow-none"
          ref={tip}
          style={{ top: hover.y + 12 }}
        >
          {hover.text}
        </div>
      )}
    </div>
  );
}
