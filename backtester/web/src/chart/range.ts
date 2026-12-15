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

/** A jump's padding in bars of the run's highest timeframe (D-1). */
export const JUMP_BARS = 10;
/** How far past its padded target a jump loads at least, so a weekend or holiday beside it has
 * bars to count the padding along (B6-one-paint D-1). */
export const CLOSED_REACH = 4 * 86400;

/** What a jump shows: `from` to `to` (UTC seconds) with `pad` seconds either side, counted along
 * the drawn bars (AC-4). */
export type Target = { from: number; to: number; pad: number };

/** Seconds in one bar of the run's highest timeframe: the longest of the record's `timeframes`,
 * or its `timeframe` when it has none (AC-3). */
export function highestSeconds(record: {
  timeframe: string;
  timeframes?: { timeframe: string }[] | null;
}): number {
  const names = record.timeframes?.length
    ? record.timeframes.map((t) => t.timeframe)
    : [record.timeframe];
  return Math.max(...names.map((name) => TIMEFRAME_SECONDS[name] ?? 60));
}

/** The run's bars: the first bar's open to the last bar's close, both of the record's lowest
 * `timeframe`, held inside the period; a jump's view ends there (AC-6). A run with no bars spans
 * its period. */
export function runSpan(record: {
  timeframe: string;
  period: { start_utc: string; end_utc: string };
  bars: { first_utc: string | null; last_utc: string | null };
}): Range {
  const start = isoSeconds(record.period.start_utc);
  const end = isoSeconds(record.period.end_utc);
  const { first_utc: first, last_utc: last } = record.bars;
  const close = last ? isoSeconds(last) + (TIMEFRAME_SECONDS[record.timeframe] ?? 60) : end;
  return [first ? Math.max(isoSeconds(first), start) : start, Math.min(close, end)];
}

/** The whole period, the widest view: the period's start to the later of its end and `streamEnd`
 * (a running run's stream reaches the chart before its record does), at least one bar of the
 * lowest `timeframe` wide. A live run's period ends at its start until a bar after the start
 * closes; a view of no width would ask the chart for `from` = `to`, which answers 422
 * (live-start AC-16, as the API's own no-range answer does, AC-10). */
export function wholeRange(
  record: { timeframe: string; period: { start_utc: string; end_utc: string } },
  streamEnd: number | null,
): Range {
  const start = isoSeconds(record.period.start_utc);
  const end = Math.max(isoSeconds(record.period.end_utc), streamEnd ?? 0);
  return [start, Math.max(end, start + (TIMEFRAME_SECONDS[record.timeframe] ?? 60))];
}

/** The target of an order, signal or log row: its time, padded by 10 bars of `top` (AC-1). */
export function rowTarget(time: number, top: number): Target {
  return { from: time, to: time, pad: JUMP_BARS * top };
}

/** The target of a trade: its entry to its exit, padded by half that span or by 10 bars of
 * `top`, whichever is longer (AC-2). */
export function tradeTarget(trade: Span, top: number): Target {
  const from = isoSeconds(trade.entry_time);
  const to = isoSeconds(trade.exit_time);
  return { from, to, pad: Math.max((to - from) / 2, JUMP_BARS * top) };
}

/** The chart range a jump asks for: its padded target loaded as a view, one width either side
 * (B2-run-viewer AC-27), widened to reach 4 days past the padded target on each side, in whole
 * seconds (B6-one-paint AC-1, D-1). */
export function jumpRange(t: Target): Range {
  const a = t.from - t.pad;
  const b = t.to + t.pad;
  const w = b - a;
  return [
    Math.floor(Math.min(a - w, a - CLOSED_REACH)),
    Math.ceil(Math.max(b + w, b + CLOSED_REACH)),
  ];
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
