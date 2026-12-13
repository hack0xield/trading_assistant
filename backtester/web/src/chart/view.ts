import { indexTime, type Range, type Target } from "./range";

/** The bars a logical range is read against: their open times and the chart timeframe's seconds. */
export type Bars = { times: number[]; seconds: number };

/** What a logical-range change means for the view: the user's pan or zoom (its times, whether the
 * number of visible bars changed, whether it was cut to the whole period and must be placed), the
 * layout's (put `place` back) or nothing to do. */
export type ViewChange =
  | { user: Range; zoomed: boolean; clamped: boolean }
  | { place: Range }
  | null;

/** The chart bar index (fractional) at time `t`, the inverse of `indexTime`: interpolated between
 * the loaded bars, extrapolated by whole `seconds` past either end. `setVisibleRange` would round
 * both ends to whole bars, and each reload would move the view by up to a bar (AC-93). */
export function timeIndex(times: number[], t: number, seconds: number): number {
  const n = times.length;
  if (n === 0) return 0;
  const first = times[0] as number;
  const last = times[n - 1] as number;
  if (t <= first) return (t - first) / seconds;
  if (t >= last) return n - 1 + (t - last) / seconds;
  let lo = 0;
  let hi = n - 1;
  while (hi - lo > 1) {
    const mid = (lo + hi) >> 1;
    if ((times[mid] as number) <= t) lo = mid;
    else hi = mid;
  }
  const a = times[lo] as number;
  return lo + (t - a) / ((times[hi] as number) - a);
}

/** The view of a jump on the drawn bars: `t.pad / seconds` bars on each side of the target,
 * counted from the last bar at or before `t.from` and the first at or after `t.to`, so hours with
 * no bars take no space (AC-4, AC-5); each end held inside `span`, the run's first bar's open to
 * its last bar's close (`runSpan`, AC-6). */
export function barView(times: number[], seconds: number, t: Target, span: Range): Range {
  const n = t.pad / seconds;
  const left = indexTime(times, Math.floor(timeIndex(times, t.from, seconds)) - n, seconds);
  const right = indexTime(times, Math.ceil(timeIndex(times, t.to, seconds)) + n, seconds);
  return [Math.max(left, span[0]), Math.min(right, span[1])];
}

/** A view up to this much wider than the whole period is rounding of bar times, not a zoom-out. */
const MAX_OVER_WHOLE = 1.02;
/** A change of the visible bar count by more than this share of it is a zoom, not a pan. */
const ZOOM_SHARE = 0.01;

/** Decides by the order of events, not by time windows (plan 1.4), whether a logical-range change
 * of the chart is the user's: it is when an input (a wheel, a drag, a touch move) came after the
 * last programmatic change (`setData`, `setVisibleRange`, series and panes). Any other change is
 * the layout's, and the wanted range is put back. A user's change is turned into times with the
 * bars drawn now: a programmatic change would have made it the layout's (AC-28, AC-92). */
export class ViewTracker {
  /** The time range the user wants to see; restored after every reload and layout change. */
  wanted: Range;
  /** The widest view (AC-65, AC-67). */
  whole: Range;
  /** The jump waiting for the answer to the range it asked for, `jumpRange(pending)`; it lands
   * only on that answer (B6-one-paint AC-2, D-1). */
  pending: Target | null = null;
  /** The target of the last placed jump, while the view is unmoved since (AC-13). */
  placed: Target | null = null;
  /** The Whole run, − or + waiting for the answer to `asked`, `requestRange(view)`; it lands only
   * on that answer, with auto-scale on when `resetPrice` (B6-one-paint AC-6, Constraint 1.2). */
  change: { view: Range; asked: Range; resetPrice: boolean } | null = null;
  private seq = 0;
  private lastInput = -1;
  private lastProgrammatic = 0;
  private depth = 0;
  private width = 0;

  constructor(initial: Range) {
    this.wanted = initial;
    this.whole = initial;
  }

  /** A wheel, a pointer move with a button pressed or a touch move on the chart. */
  input(): void {
    this.lastInput = ++this.seq;
  }

  /** Forgets the waiting and the placed jump and the waiting view change: the view was moved some
   * other way (AC-11, B6-one-paint AC-8). */
  drop(): void {
    this.pending = null;
    this.placed = null;
    this.change = null;
  }

  /** Runs a change the code makes; the range changes it causes are not the user's. */
  programmatic<T>(fn: () => T): T {
    this.depth += 1;
    this.lastProgrammatic = ++this.seq;
    try {
      return fn();
    } finally {
      this.depth -= 1;
      this.lastProgrammatic = ++this.seq;
    }
  }

  /** Sets the visible bar count a later change is compared with, after a redraw. */
  measure(logical: { from: number; to: number } | null): void {
    if (logical) this.width = logical.to - logical.from;
  }

  /** What the logical-range change `logical` means, read against `bars`. */
  onLogical(logical: { from: number; to: number } | null, bars: Bars): ViewChange {
    if (!logical) return null;
    const width = logical.to - logical.from;
    const zoomed = this.width > 0 && Math.abs(width - this.width) > width * ZOOM_SHARE;
    this.width = width;
    if (this.depth > 0) return null;
    if (this.lastInput < this.lastProgrammatic) return { place: this.wanted };
    // The user's pan or zoom drops a waiting jump or view change and ends the placed jump (AC-11,
    // AC-13, B6-one-paint AC-8).
    this.drop();
    // With no loaded bars the logical range has no times: keep the last requested range (6.16).
    if (bars.times.length === 0) return null;
    let range: Range = [
      indexTime(bars.times, logical.from, bars.seconds),
      indexTime(bars.times, logical.to, bars.seconds),
    ];
    const [w0, w1] = this.whole;
    const clamped = range[1] - range[0] > (w1 - w0) * MAX_OVER_WHOLE;
    if (clamped) range = [w0, w1];
    this.wanted = range;
    return { user: range, zoomed, clamped };
  }
}
