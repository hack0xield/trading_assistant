import type { Chart } from "@/api/queries";
import type { Drawing, LineDrawing } from "./elements";
import type { Range } from "./range";

export type PriceRange = { min: number; max: number };

// `LineType.WithSteps` of lightweight-charts: a `level` holds each value until the next.
const STEPS = 1;

/** The price range the auto-scale fits (AC-79, plan 1.5 (b)): the lows and highs of the candles
 * whose times fall in `[from, to]`, and every element's values drawn there, shown or hidden in
 * the legend (D-6). That is a line's points in the range and its values where it crosses `from`
 * and `to` (interpolated in time, held for a `level`), each zone that overlaps the range, and each
 * marker in it. Trade and order lines are not elements and don't count. Null with nothing there. */
export function autoRange(
  bars: Chart["bars"],
  drawings: readonly Drawing[],
  from: number,
  to: number,
): PriceRange | null {
  const range = { min: Number.POSITIVE_INFINITY, max: Number.NEGATIVE_INFINITY };
  const { time, low, high } = bars;
  for (let i = firstAtOrAfter(time, from); i < time.length && (time[i] as number) <= to; i++) {
    widen(range, low[i] as number);
    widen(range, high[i] as number);
  }
  for (const d of drawings) {
    if (d.type === "line") lineRange(range, d, from, to);
    else if (d.type === "zone") {
      for (const r of d.rects) {
        if (r.t2 < from || r.t1 > to) continue;
        widen(range, r.low);
        widen(range, r.high);
      }
    } else {
      for (const dot of d.dots) if (dot.time >= from && dot.time <= to) widen(range, dot.price);
    }
  }
  return range.min <= range.max ? range : null;
}

function widen(range: PriceRange, value: number): void {
  if (value < range.min) range.min = value;
  if (value > range.max) range.max = value;
}

/** The index of the first time at or after `t` in the sorted `times`. */
function firstAtOrAfter(times: number[], t: number): number {
  let lo = 0;
  let hi = times.length;
  while (lo < hi) {
    const mid = (lo + hi) >> 1;
    if ((times[mid] as number) < t) lo = mid + 1;
    else hi = mid;
  }
  return lo;
}

/** A line's drawn values in `[from, to]`: its points there, and where a segment between two
 * values crosses `from` or `to`, its value there. A whitespace point breaks the line (AC-34). */
function lineRange(range: PriceRange, d: LineDrawing, from: number, to: number): void {
  const steps = d.options.lineType === STEPS;
  // The last value point before this one; NaN after a whitespace point.
  let pt = Number.NaN;
  let pv = Number.NaN;
  const at = (edge: number, t: number, v: number) => {
    if (edge > pt && edge < t) widen(range, steps ? pv : pv + ((v - pv) * (edge - pt)) / (t - pt));
  };
  for (const point of d.data) {
    const t = point.time as number;
    if (!("value" in point)) {
      pt = Number.NaN;
      continue;
    }
    const v = point.value;
    if (t >= from && t <= to) widen(range, v);
    if (!Number.isNaN(pt)) {
      at(from, t, v);
      at(to, t, v);
    }
    if (t > to) return;
    pt = t;
    pv = v;
  }
}

/** A price scale's visible range, as the library's `priceScale().getVisibleRange()` gives it: the
 * prices between the scale margins. */
export type PriceSpan = { from: number; to: number };

/** The candle pane's scale margins (the library's defaults): the share of the pane above `to` and
 * below `from`. */
export const MARGINS = { top: 0.2, bottom: 0.1 } as const;

/** A zoom or price factor, the same in both languages (AC-81, plan 1.5 (a)): one decimal below 10
 * (`3.2`), else a whole number with a comma between thousands (`1,234`). */
export function formatFactor(f: number): string {
  const tenth = Math.round(f * 10) / 10;
  if (tenth < 10) return tenth.toFixed(1);
  return String(Math.round(f)).replace(/\B(?=(\d{3})+(?!\d))/g, ",");
}

/** The whole period's length over the visible span: Whole run is 1 (AC-81, D-7). */
export function zoomFactor(whole: Range, visible: Range): number {
  const span = visible[1] - visible[0];
  return span > 0 ? (whole[1] - whole[0]) / span : 1;
}

/** The auto-scale price range of the visible range over the visible price range (AC-84). Both
 * spans are between the margins, which take the same share of the pane in both, so the ratio is
 * that of the whole pane's spans and a scale just switched to manual reads 1 (plan 1.6). */
export function priceFactor(auto: PriceSpan, visible: PriceSpan): number {
  const span = visible.to - visible.from;
  return span > 0 ? (auto.to - auto.from) / span : 1;
}

/** `visible` scaled about its centre so its factor of AC-84 stays within `[lo, hi]` (AC-87);
 * `visible` itself when it already is. */
export function clampFactor(
  visible: PriceSpan,
  auto: PriceSpan,
  lo: number,
  hi: number,
): PriceSpan {
  const f = priceFactor(auto, visible);
  if (f >= lo && f <= hi) return visible;
  const half = (auto.to - auto.from) / (f > hi ? hi : lo) / 2;
  const centre = (visible.from + visible.to) / 2;
  return { from: centre - half, to: centre + half };
}

/** The share of the pane, at most, that part of the candles' range must keep inside it. */
const KEEP = 0.05;

/** `visible` shifted the least so that part of the visible candles' range `lowHigh` stays in the
 * price pane, margins included (AC-88): the smaller of that range and 5 % of the pane. `visible`
 * itself when it already does; null when there are no candles, so the drag is free (6.21). */
export function clampPan(
  visible: PriceSpan,
  lowHigh: PriceRange | null,
  margins: { top: number; bottom: number } = MARGINS,
): PriceSpan | null {
  if (!lowHigh) return null;
  const pane = (visible.to - visible.from) / (1 - margins.top - margins.bottom);
  const bottom = visible.from - margins.bottom * pane;
  const top = visible.to + margins.top * pane;
  const keep = Math.min(lowHigh.max - lowHigh.min, KEEP * pane);
  let shift = 0;
  if (bottom > lowHigh.max - keep) shift = lowHigh.max - keep - bottom;
  else if (top < lowHigh.min + keep) shift = lowHigh.min + keep - top;
  return shift === 0 ? visible : { from: visible.from + shift, to: visible.to + shift };
}
