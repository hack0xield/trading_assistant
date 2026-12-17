import { describe, expect, it } from "vitest";
import type { Chart } from "@/api/queries";
import { type Equity, equityPoints, type Orders, orderSegments, placedCount } from "./orders";
import type { ChartColors } from "./series";

const COLORS = { buy: "#buy", short: "#short" } as ChartColors;
const T = [100, 200, 300, 400];
const CHART = { from: 100, to: 500, bars: { time: T } } as Chart;

type Row = [number | null, number, string, string, string, number | null];
function orders(rows: Row[]): Orders {
  return {
    order_id: rows.map((r) => r[0]),
    time: rows.map((r) => r[1]),
    event: rows.map((r) => r[2]),
    type: rows.map((r) => r[3]),
    side: rows.map((r) => r[4]),
    price: rows.map((r) => r[5]),
    volume: rows.map(() => 1),
    sl: rows.map(() => null),
    tp: rows.map(() => null),
    expires: rows.map(() => null),
    oco: rows.map(() => null),
    fill_price: rows.map(() => null),
    reason: rows.map(() => null),
    position_id: rows.map(() => null),
    tag: rows.map(() => null),
  };
}

describe("orderSegments", () => {
  it("AC-32: from placed to filled on the bars holding the times, labelled with side, type and price", () => {
    const o = orders([
      [1, 130, "placed", "limit", "buy", 1.08],
      [1, 330, "filled", "limit", "buy", 1.08],
      [2, 210, "placed", "stop", "sell", 1.0705],
      [2, 220, "cancelled", "stop", "sell", null],
    ]);
    expect(orderSegments(o, CHART, COLORS, 3)).toEqual([
      { t1: 100, p1: 1.08, t2: 300, p2: 1.08, color: "#buy", dashed: true, label: "BUY LMT 1.080" },
      {
        t1: 200,
        p1: 1.0705,
        t2: 200,
        p2: 1.0705,
        color: "#short",
        dashed: true,
        label: "SELL STP 1.071",
      },
    ]);
  });

  it("AC-32: a changed price starts a new segment", () => {
    const o = orders([
      [1, 100, "placed", "limit", "buy", 1.0],
      [1, 200, "changed", "limit", "buy", 1.1],
      [1, 300, "expired", "limit", "buy", null],
    ]);
    const out = orderSegments(o, CHART, COLORS, 1);
    expect(out.map((s) => [s.t1, s.t2, s.p1, s.label])).toEqual([
      [100, 200, 1.0, "BUY LMT 1.0"],
      [200, 300, 1.1, "BUY LMT 1.1"],
    ]);
  });

  it("plan 1.8: one that began before the bars starts at the first, one still open ends at the last, one outside is left out", () => {
    const o = orders([
      [1, 10, "placed", "limit", "buy", 1.0],
      [1, 250, "rejected", "limit", "buy", null],
      [2, 350, "placed", "limit", "sell", 2.0],
      [3, 20, "placed", "stop", "buy", 3.0],
      [3, 30, "filled", "stop", "buy", null],
      [4, 600, "placed", "stop", "buy", 4.0],
    ]);
    const out = orderSegments(o, CHART, COLORS, 0);
    expect(out.map((s) => [s.t1, s.t2, s.p1])).toEqual([
      [100, 200, 1.0],
      [300, 400, 2.0],
    ]);
  });

  it("types other than limit and stop and rows without an id draw nothing", () => {
    const o = orders([
      [null, 100, "placed", "position", "buy", 1],
      [5, 100, "placed", "market", "buy", 1],
    ]);
    expect(orderSegments(o, CHART, COLORS, 1)).toEqual([]);
    expect(placedCount(o)).toBe(0);
  });
});

describe("placedCount", () => {
  it("AC-37: the limit and stop orders placed", () => {
    const o = orders([
      [1, 100, "placed", "limit", "buy", 1],
      [1, 110, "filled", "limit", "buy", 1],
      [2, 100, "placed", "stop", "buy", 1],
      [3, 100, "placed", "market", "buy", 1],
    ]);
    expect(placedCount(o)).toBe(2);
    expect(placedCount(undefined)).toBe(0);
  });
});

describe("equityPoints", () => {
  const values = (points: { value: number }[]) => points.map((p) => p.value);

  it("AC-13, AC-14: a point on every loaded bar, the last row in or before it, flat to the last bar", () => {
    const e: Equity = {
      time: [50, 130, 150, 250, 900],
      balance: [100, 110, 120, 90, 1],
      drawdown_usd: [0, 0, 0, 30, 0],
    };
    const { balance, drawdown } = equityPoints(e, CHART);
    expect(balance).toEqual([
      { time: 100, value: 120 },
      { time: 200, value: 90 },
      { time: 300, value: 90 },
      { time: 400, value: 90 },
    ]);
    expect(values(drawdown)).toEqual([-0, -30, -30, -30]);
    expect(drawdown.map((d) => d.time)).toEqual(T);
  });

  it("6.9: one row and no trade → flat at the starting balance and zero drawdown on every bar", () => {
    const e: Equity = { time: [100], balance: [100000], drawdown_usd: [0] };
    const { balance, drawdown } = equityPoints(e, CHART);
    expect(balance.map((b) => b.time)).toEqual(T);
    expect(values(balance)).toEqual([100000, 100000, 100000, 100000]);
    expect(values(drawdown)).toEqual([-0, -0, -0, -0]);
  });

  it("6.10: bars before the first row get no point; the curve starts on the bar holding it", () => {
    const e: Equity = { time: [250, 320], balance: [100, 95], drawdown_usd: [0, 5] };
    const { balance, drawdown } = equityPoints(e, CHART);
    expect(balance).toEqual([
      { time: 200, value: 100 },
      { time: 300, value: 95 },
      { time: 400, value: 95 },
    ]);
    expect(values(drawdown)).toEqual([-0, -5, -5]);
    const before: Equity = { time: [600], balance: [100], drawdown_usd: [0] };
    expect(equityPoints(before, CHART)).toEqual({ balance: [], drawdown: [] });
  });

  it("AC-15: a view between two trades, with no row in it, is flat at the balance then in force", () => {
    const e: Equity = { time: [10, 40, 700], balance: [100, 104, 90], drawdown_usd: [0, 0, 14] };
    const { balance, drawdown } = equityPoints(e, CHART);
    expect(balance.map((b) => b.time)).toEqual(T);
    expect(values(balance)).toEqual([104, 104, 104, 104]);
    expect(values(drawdown)).toEqual([-0, -0, -0, -0]);
  });

  it("6.14: an exit at 10:30 on H1 bars takes its balance from the 10:00 bar", () => {
    const h = 3600;
    const bars = [9 * h, 10 * h, 11 * h];
    const chart = { from: 9 * h, to: 12 * h, bars: { time: bars } } as Chart;
    const e: Equity = { time: [9 * h, 10.5 * h], balance: [100, 110], drawdown_usd: [0, 0] };
    const { balance } = equityPoints(e, chart);
    expect(balance).toEqual([
      { time: 9 * h, value: 100 },
      { time: 10 * h, value: 110 },
      { time: 11 * h, value: 110 },
    ]);
  });

  it("rows after the last bar but before `to` count on the last bar; none means no points", () => {
    const e: Equity = { time: [100, 450], balance: [100, 80], drawdown_usd: [0, 20] };
    expect(values(equityPoints(e, CHART).balance)).toEqual([100, 100, 100, 80]);
    const empty = { ...CHART, bars: { time: [] } } as unknown as Chart;
    expect(equityPoints(e, empty)).toEqual({ balance: [], drawdown: [] });
  });
});
