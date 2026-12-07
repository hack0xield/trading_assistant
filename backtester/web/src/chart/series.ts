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

// No design yet (B1-minimal-chart 3.5): a short fixed list, until DESIGN.md gives the tokens.
export const LINE_COLORS = ["#2962ff", "#ff6d00", "#8e24aa", "#00897b", "#6d4c41"];
const LONG = "#1565c0";
const SHORT = "#c62828";
const EXIT = "#455a64";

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

/** One line per recorded element, in the API's order (AC-26). */
export function lines(chart: Chart): { name: string; data: LineData<UTCTimestamp>[] }[] {
  return chart.elements.map((e) => ({
    name: e.name,
    data: e.time.map((t, i) => ({ time: ts(t), value: e.value[i] as number })),
  }));
}

/** ▲ below the entry bar of a long, ▼ above a short's, ● at the exit price on the exit bar
 * (AC-25, plan 1.11). Sorted by time; a stable sort keeps an exit before the entry on its bar. */
export function markers(trades: Trade[]): SeriesMarker<UTCTimestamp>[] {
  const out: SeriesMarker<UTCTimestamp>[] = [];
  for (const t of trades) {
    const long = t.direction === "long";
    const entry: SeriesMarkerBar<UTCTimestamp> = {
      time: ts(isoSeconds(t.entry_time)),
      position: long ? "belowBar" : "aboveBar",
      shape: long ? "arrowUp" : "arrowDown",
      color: long ? LONG : SHORT,
    };
    const exit: SeriesMarkerPrice<UTCTimestamp> = {
      time: ts(isoSeconds(t.exit_time)),
      position: "atPriceMiddle",
      shape: "circle",
      color: EXIT,
      price: t.exit_price,
    };
    out.push(entry, exit);
  }
  return out.sort((a, b) => a.time - b.time);
}
