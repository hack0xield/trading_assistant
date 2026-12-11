import type {
  CandlestickData,
  LineData,
  SeriesMarker,
  SeriesMarkerBar,
  SeriesMarkerPrice,
  UTCTimestamp,
} from "lightweight-charts";
import type { Chart, Trade } from "@/api/queries";
import { isoSeconds } from "@/lib/time";
import type { Segment } from "./primitives/segments";
import { barAt } from "./range";

/** The data colours of the active theme, read from the CSS variables (`DESIGN.md` Chart, AC-54). */
export type ChartColors = {
  buy: string;
  short: string;
  profit: string;
  loss: string;
  exit: string;
  candle: string;
  grid: string;
  foreground: string;
  muted: string;
  surface: string;
  border: string;
  elements: string[];
};

const ts = (seconds: number) => seconds as UTCTimestamp;

/** The run's bars as candlesticks; times are UTC seconds, unchanged (plan 1.10). */
export function candles(chart: Chart): CandlestickData<UTCTimestamp>[] {
  const { time, open, high, low, close } = chart.bars;
  return time.map((t, i) => ({
    time: ts(t),
    open: open[i] as number,
    high: high[i] as number,
    low: low[i] as number,
    close: close[i] as number,
  }));
}

/** One line per `line` or `level` element, in the API's order, from its `used` values (AC-26);
 * zones and markers come with the legend (B2-run-viewer 2.7). */
export function lines(chart: Chart): { name: string; data: LineData<UTCTimestamp>[] }[] {
  return chart.elements
    .filter((e) => e.kind === "line" || e.kind === "level")
    .map((e) => ({
      name: e.name,
      data: e.used.time.map((t, i) => ({ time: ts(t), value: e.used.value?.[i] as number })),
    }));
}

/** The chart bar holding `t`, or null when it is outside the loaded range (plan 1.8). */
function snapped(chart: Chart, t: number): number | null {
  if (t >= chart.to) return null;
  return barAt(chart.bars.time, t);
}

/** ▲ below the entry bar of a long, ▼ above a short's, ● at the exit price on the exit bar
 * (AC-30). Trades are snapped to the loaded bars; one outside them gives no marker. Sorted by
 * time; a stable sort keeps an exit before the entry on its bar. */
export function markers(
  trades: Trade[],
  chart: Chart,
  colors: ChartColors,
): SeriesMarker<UTCTimestamp>[] {
  const out: SeriesMarker<UTCTimestamp>[] = [];
  for (const t of trades) {
    const long = t.direction === "long";
    const entryAt = snapped(chart, isoSeconds(t.entry_time));
    const exitAt = snapped(chart, isoSeconds(t.exit_time));
    if (entryAt !== null) {
      const entry: SeriesMarkerBar<UTCTimestamp> = {
        time: ts(entryAt),
        position: long ? "belowBar" : "aboveBar",
        shape: long ? "arrowUp" : "arrowDown",
        color: long ? colors.buy : colors.short,
        text: long ? "buy" : "short",
      };
      out.push(entry);
    }
    if (exitAt !== null) {
      const exit: SeriesMarkerPrice<UTCTimestamp> = {
        time: ts(exitAt),
        position: "atPriceMiddle",
        shape: "circle",
        color: colors.exit,
        price: t.exit_price,
        text: "exit",
      };
      out.push(exit);
    }
  }
  return out.sort((a, b) => a.time - b.time);
}

/** Per trade: the thin solid entry-to-exit connector (AC-30), and a dashed line at its initial
 * stop loss and take profit from entry to exit when it has them (AC-31). An end outside the
 * loaded bars is clipped to the first or last bar (the connector keeps its slope there); a trade
 * wholly outside them draws nothing. */
export function tradeSegments(trades: Trade[], chart: Chart, colors: ChartColors): Segment[] {
  const out: Segment[] = [];
  const times = chart.bars.time;
  const first = times[0];
  const last = times[times.length - 1];
  if (first === undefined || last === undefined) return out;
  for (const t of trades) {
    const entry = isoSeconds(t.entry_time);
    const exit = isoSeconds(t.exit_time);
    if (entry >= chart.to || exit < first) continue;
    const t1 = barAt(times, entry) ?? first;
    const t2 = exit >= chart.to ? last : (barAt(times, exit) ?? first);
    const slope = exit > entry ? (t.exit_price - t.entry_price) / (exit - entry) : 0;
    const at = (when: number, clipped: boolean, own: number) =>
      clipped ? t.entry_price + slope * (when - entry) : own;
    out.push({
      t1,
      p1: at(first, entry < first, t.entry_price),
      t2,
      p2: at(last, exit >= chart.to, t.exit_price),
      color: colors.exit,
      dashed: false,
      width: 1,
    });
    if (t.initial_sl != null) {
      out.push({ t1, p1: t.initial_sl, t2, p2: t.initial_sl, color: colors.loss, dashed: true });
    }
    if (t.initial_tp != null) {
      out.push({ t1, p1: t.initial_tp, t2, p2: t.initial_tp, color: colors.profit, dashed: true });
    }
  }
  return out;
}
