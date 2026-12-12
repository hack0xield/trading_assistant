import type { Trade } from "@/api/queries";
import { isoSeconds } from "@/lib/time";

export type Range = [number, number];

/** Seconds in one bar of each chart timeframe (AC-9). */
export const TIMEFRAME_SECONDS: Record<string, number> = {
  M1: 60,
  M5: 300,
  M15: 900,
  M30: 1800,
  H1: 3600,
  H4: 14400,
  D1: 86400,
};

/** `from` and `to` of a chart request: one visible width either side of the view (AC-27, plan 1.7). */
export function requestRange(visible: Range): Range {
  const width = visible[1] - visible[0];
  return [Math.floor(visible[0] - width), Math.ceil(visible[1] + width)];
}

/** Whether the view needs a new answer: it was zoomed, or it left the loaded range (AC-28). */
export function needsLoad(visible: Range, loaded: Range, zoomed: boolean): boolean {
  return zoomed || visible[0] < loaded[0] || visible[1] > loaded[1];
}

/** The open time of the last bar at or before `t`, or null before the first bar (plan 1.8).
 * `times` is sorted. */
export function barAt(times: number[], t: number): number | null {
  let lo = 0;
  let hi = times.length - 1;
  let found = -1;
  while (lo <= hi) {
    const mid = (lo + hi) >> 1;
    if ((times[mid] as number) <= t) {
      found = mid;
      lo = mid + 1;
    } else hi = mid - 1;
  }
  return found < 0 ? null : (times[found] as number);
}

const MIN_PAD_BARS = 10;
/** How far, as a share of its width, the visible range may sit from the view a ‹ or › press set
 * and still count as that view: the chart rounds the times it places to its bars. */
const SAME_VIEW = 0.01;

type Span = Pick<Trade, "entry_time" | "exit_time">;

/** The view of a trade: its entry to its exit with half the span, at least 10 chart bars, either
 * side (founder, 2026-12-11). */
export function tradeView(trade: Span, barSeconds: number): Range {
  const entry = isoSeconds(trade.entry_time);
  const exit = isoSeconds(trade.exit_time);
  const pad = Math.max((exit - entry) / 2, MIN_PAD_BARS * barSeconds);
  return [entry - pad, exit + pad];
}

/** The view of an order, signal or log row: its time with 10 chart bars either side (AC-27). */
export function viewAround(time: number, barSeconds: number): Range {
  return [time - MIN_PAD_BARS * barSeconds, time + MIN_PAD_BARS * barSeconds];
}

/** What a ‹ or › press set: the index of the trade it went to and the exact view it set. */
export type Step = { index: number; view: Range };

/** Whether `visible` is still the view `step` set: the user has not panned or zoomed since. The
 * reload after a press keeps the time range (plan 1.7), whatever its new timeframe. */
export function unmoved(step: Step, visible: Range): boolean {
  const tolerance = (step.view[1] - step.view[0]) * SAME_VIEW;
  return (
    Math.abs(visible[0] - step.view[0]) <= tolerance &&
    Math.abs(visible[1] - step.view[1]) <= tolerance
  );
}

/** The index of the trade › (`1`) or ‹ (`-1`) goes to from `centre`: › the first trade whose
 * entry is after it, ‹ the last whose exit is before it; among equal times › takes the first in
 * the trades' order and ‹ the last (founder, 2026-12-11). Null when there is none. */
function fromCentre(trades: Span[], centre: number, dir: -1 | 1): number | null {
  let best: number | null = null;
  let bestTime = 0;
  for (const [i, t] of trades.entries()) {
    const time = isoSeconds(dir === 1 ? t.entry_time : t.exit_time);
    const better =
      dir === 1
        ? time > centre && (best === null || time < bestTime)
        : time < centre && (best === null || time >= bestTime);
    if (better) {
      best = i;
      bestTime = time;
    }
  }
  return best;
}

/** The trade a ‹ (`-1`) or › (`1`) press goes to and its view. From the view the last press set
 * (`last`, unmoved since) it is the neighbour in the trades' order, so trades with equal times are
 * each visited once; from any other view it counts from the visible range's centre. Null when
 * there is none. */
export function stepTrade(
  trades: Span[],
  visible: Range,
  dir: -1 | 1,
  barSeconds: number,
  last: Step | null,
): Step | null {
  const index =
    last !== null && unmoved(last, visible)
      ? last.index + dir
      : fromCentre(trades, (visible[0] + visible[1]) / 2, dir);
  const trade = index === null ? undefined : trades[index];
  return index !== null && trade ? { index, view: tradeView(trade, barSeconds) } : null;
}

/** The time at chart bar index `i` (fractional): the bar's open time inside the loaded bars,
 * extrapolated by whole `barSeconds` past either end. Weekend gaps are not extrapolated, so a
 * view beyond the loaded bars is approximate, which is enough to decide to load. */
export function indexTime(times: number[], i: number, barSeconds: number): number {
  const n = times.length;
  if (n === 0) return 0;
  if (i < 0) return (times[0] as number) + i * barSeconds;
  if (i > n - 1) return (times[n - 1] as number) + (i - (n - 1)) * barSeconds;
  const lo = Math.floor(i);
  const hi = Math.min(lo + 1, n - 1);
  const a = times[lo] as number;
  return a + ((times[hi] as number) - a) * (i - lo);
}
