import type { LineData, UTCTimestamp } from "lightweight-charts";
import type { Chart } from "@/api/queries";
import type { components } from "@/api/schema";
import type { Segment } from "./primitives/segments";
import { barAt } from "./range";
import type { ChartColors } from "./series";

export type Orders = components["schemas"]["OrdersColumnsOut"];
export type Equity = components["schemas"]["EquityOut"];

const KIND: Record<string, string> = { limit: "LMT", stop: "STP" };
const ENDS = new Set(["filled", "cancelled", "expired", "rejected"]);

type Open = { t: number; price: number; side: string; type: string };

/** The dashed price line of each limit or stop order, from its `placed` event to its end event,
 * a new segment from each `changed` price, labelled `BUY LMT` and the price in the instrument's
 * digits (AC-32). Times snap to the loaded bars (plan 1.8): an order that began before them
 * starts at the first bar, one that ends after them at the last, and one wholly outside is left
 * out. */
export function orderSegments(
  orders: Orders,
  chart: Chart,
  colors: ChartColors,
  digits: number,
): Segment[] {
  const times = chart.bars.time;
  const first = times[0];
  const last = times[times.length - 1];
  if (first === undefined || last === undefined) return [];
  const out: Segment[] = [];
  const open = new Map<number, Open>();

  const close = (o: Open, end: number) => {
    if (o.t >= chart.to || end < first) return;
    const t1 = barAt(times, o.t) ?? first;
    const t2 = end >= chart.to ? last : (barAt(times, end) ?? first);
    if (t2 < t1) return;
    const side = o.side === "buy" ? "BUY" : "SELL";
    out.push({
      t1,
      p1: o.price,
      t2,
      p2: o.price,
      color: o.side === "buy" ? colors.buy : colors.short,
      dashed: true,
      label: `${side} ${KIND[o.type]} ${o.price.toFixed(digits)}`,
    });
  };

  orders.time.forEach((t, i) => {
    const id = orders.order_id[i];
    const type = orders.type[i] as string;
    const event = orders.event[i] as string;
    if (id === null || id === undefined || !(type in KIND)) return;
    const price = orders.price[i];
    const current = open.get(id);
    if (event === "placed" && price !== null && price !== undefined) {
      open.set(id, { t, price, side: orders.side[i] as string, type });
    } else if (current && event === "changed") {
      close(current, t);
      open.set(id, { ...current, t, price: price ?? current.price });
    } else if (current && ENDS.has(event)) {
      close(current, t);
      open.delete(id);
    }
  });
  for (const o of open.values()) close(o, chart.to);
  return out;
}

/** Limit and stop orders placed (AC-37). */
export function placedCount(orders: Orders | undefined): number {
  if (!orders) return 0;
  return orders.event.filter((e, i) => e === "placed" && (orders.type[i] as string) in KIND).length;
}

/** The equity curve on the chart bars: a point on every loaded bar from the bar holding the run's
 * first equity row on, at the balance of the last row in that bar or before it, so a row's value
 * starts on the bar holding its time and runs flat to the next row or the last bar; a row before
 * the loaded bars counts on the first bar, one at or after `chart.to` is dropped (AC-13–AC-15).
 * One pass over bars and rows (plan 1.5). Drawdown is `-drawdown_usd`. */
export function equityPoints(
  equity: Equity,
  chart: Chart,
): { balance: LineData<UTCTimestamp>[]; drawdown: LineData<UTCTimestamp>[] } {
  const times = chart.bars.time;
  const rows = equity.time;
  const balance: LineData<UTCTimestamp>[] = [];
  const drawdown: LineData<UTCTimestamp>[] = [];
  let row = 0;
  let last = -1;
  times.forEach((t, k) => {
    const end = Math.min(times[k + 1] ?? chart.to, chart.to);
    while (row < rows.length && (rows[row] as number) < end) last = row++;
    if (last < 0) return;
    const time = t as UTCTimestamp;
    balance.push({ time, value: equity.balance[last] as number });
    drawdown.push({ time, value: -(equity.drawdown_usd[last] as number) });
  });
  return { balance, drawdown };
}
