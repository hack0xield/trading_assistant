import { describe, expect, it } from "vitest";
import type { Chart, Trade } from "@/api/queries";
import { candles, lines, markers } from "./series";

const T = 1740992400; // 2025-03-03 09:00 UTC
const H = 3600;

const CHART: Chart = {
  bars: {
    time: [T, T + H, T + 2 * H],
    open: [1.1, 1.2, 1.3],
    high: [1.15, 1.25, 1.35],
    low: [1.05, 1.15, 1.25],
    close: [1.12, 1.22, 1.32],
  },
  elements: [
    { name: "SMA 2", time: [T + H, T + 2 * H], value: [1.17, 1.27] },
    { name: "SMA 3", time: [T + 2 * H], value: [1.22] },
  ],
};

function trade(over: Partial<Trade>): Trade {
  return {
    direction: "long",
    entry_time: "2025-03-03T10:00:00Z",
    entry_price: 1.2,
    exit_time: "2025-03-03T11:00:00Z",
    exit_price: 1.3,
    volume: 1,
    points: 10,
    usd: 100,
    exit_reason: "signal",
    ...over,
  };
}

describe("candles", () => {
  it("zips the columns, times unchanged (plan 1.10)", () => {
    expect(candles(CHART)).toEqual([
      { time: T, open: 1.1, high: 1.15, low: 1.05, close: 1.12 },
      { time: T + H, open: 1.2, high: 1.25, low: 1.15, close: 1.22 },
      { time: T + 2 * H, open: 1.3, high: 1.35, low: 1.25, close: 1.32 },
    ]);
  });

  it("one bar gives one candle (6.9)", () => {
    const one: Chart = {
      bars: { time: [T], open: [1], high: [2], low: [0.5], close: [1.5] },
      elements: [],
    };
    expect(candles(one)).toHaveLength(1);
    expect(lines(one)).toEqual([]);
  });
});

describe("lines", () => {
  it("one line per element, in the API's order (AC-26)", () => {
    expect(lines(CHART)).toEqual([
      {
        name: "SMA 2",
        data: [
          { time: T + H, value: 1.17 },
          { time: T + 2 * H, value: 1.27 },
        ],
      },
      { name: "SMA 3", data: [{ time: T + 2 * H, value: 1.22 }] },
    ]);
  });
});

describe("markers", () => {
  it("long: ▲ below the entry bar, ● at the exit price on the exit bar (AC-25, plan 1.11)", () => {
    const [entry, exit] = markers([trade({})]);
    expect(entry).toMatchObject({ time: T + H, shape: "arrowUp", position: "belowBar" });
    expect(exit).toMatchObject({
      time: T + 2 * H,
      shape: "circle",
      position: "atPriceMiddle",
      price: 1.3,
    });
  });

  it("short: ▼ above the entry bar", () => {
    const [entry] = markers([trade({ direction: "short" })]);
    expect(entry).toMatchObject({ time: T + H, shape: "arrowDown", position: "aboveBar" });
  });

  it("long and short entries differ in shape, not only colour", () => {
    const [long] = markers([trade({})]);
    const [short] = markers([trade({ direction: "short" })]);
    expect(long?.shape).not.toBe(short?.shape);
    expect(long?.color).toBeTruthy();
  });

  it("a reversal puts the exit and the next entry on one bar, sorted by time (6.4)", () => {
    const got = markers([
      trade({ exit_time: "2025-03-03T11:00:00Z" }),
      trade({
        direction: "short",
        entry_time: "2025-03-03T11:00:00Z",
        exit_time: "2025-03-03T11:00:00Z",
        exit_reason: "end_of_run",
      }),
    ]);
    expect(got.map((m) => [m.time, m.shape])).toEqual([
      [T + H, "arrowUp"],
      [T + 2 * H, "circle"],
      [T + 2 * H, "arrowDown"],
      [T + 2 * H, "circle"],
    ]);
  });

  it("sorts trades given out of order", () => {
    const late = trade({ entry_time: "2025-03-03T11:00:00Z", exit_time: "2025-03-03T11:00:00Z" });
    const early = trade({ entry_time: "2025-03-03T09:00:00Z", exit_time: "2025-03-03T10:00:00Z" });
    expect(markers([late, early]).map((m) => m.time)).toEqual([T, T + H, T + 2 * H, T + 2 * H]);
  });

  it("no trades, no markers (AC-28)", () => {
    expect(markers([])).toEqual([]);
  });
});
