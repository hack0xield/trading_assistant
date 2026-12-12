import { describe, expect, it } from "vitest";
import type { Chart, Trade } from "@/api/queries";
import { type ChartColors, candles, lines, markers, tradeSegments } from "./series";

const T = 1740992400; // 2025-03-03 09:00 UTC
const H = 3600;

const COLORS: ChartColors = {
  buy: "#buy",
  short: "#short",
  profit: "#profit",
  loss: "#loss",
  exit: "#exit",
  candle: "#candle",
  grid: "#grid",
  foreground: "#fg",
  muted: "#muted",
  surface: "#surface",
  border: "#border",
  elements: ["#e1", "#e2", "#e3", "#e4", "#e5"],
};

const NONE = { time: [] };

const CHART: Chart = {
  timeframe: "H1",
  from: T,
  to: T + 3 * H,
  bars: {
    time: [T, T + H, T + 2 * H],
    open: [1.1, 1.2, 1.3],
    high: [1.15, 1.25, 1.35],
    low: [1.05, 1.15, 1.25],
    close: [1.12, 1.22, 1.32],
  },
  elements: [
    {
      name: "SMA 2",
      kind: "line",
      has_final: false,
      used: { time: [T + H, T + 2 * H], value: [1.17, 1.27] },
      final: NONE,
    },
    {
      name: "SMA 3",
      kind: "level",
      has_final: false,
      used: { time: [T + 2 * H], value: [1.22] },
      final: NONE,
    },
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
    initial_sl: null,
    initial_tp: null,
    number: 1,
    ambiguous: false,
    r: null,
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
      timeframe: "H1",
      from: T,
      to: T + H,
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

describe("lines kinds", () => {
  it("draws line and level elements only, until zones and markers have their series", () => {
    const more: Chart = {
      ...CHART,
      elements: [
        ...CHART.elements,
        {
          name: "Z",
          kind: "zone",
          has_final: false,
          used: { time: [T], low: [1], high: [2] },
          final: NONE,
        },
        {
          name: "M",
          kind: "marker",
          has_final: true,
          used: { time: [T], value: [1] },
          final: NONE,
        },
      ],
    };
    expect(lines(more).map((l) => l.name)).toEqual(["SMA 2", "SMA 3"]);
  });
});

describe("markers", () => {
  it("long: ▲ buy below the entry bar, ● exit at the exit price on the exit bar (AC-30)", () => {
    const [entry, exit] = markers([trade({})], CHART, COLORS);
    expect(entry).toMatchObject({
      time: T + H,
      shape: "arrowUp",
      position: "belowBar",
      text: "buy",
      color: "#buy",
    });
    expect(exit).toMatchObject({
      time: T + 2 * H,
      shape: "circle",
      position: "atPriceMiddle",
      price: 1.3,
      text: "exit",
    });
  });

  it("short: ▼ short above the entry bar", () => {
    const [entry] = markers([trade({ direction: "short" })], CHART, COLORS);
    expect(entry).toMatchObject({
      time: T + H,
      shape: "arrowDown",
      position: "aboveBar",
      text: "short",
      color: "#short",
    });
  });

  it("long and short entries differ in shape, not only colour", () => {
    const [long] = markers([trade({})], CHART, COLORS);
    const [short] = markers([trade({ direction: "short" })], CHART, COLORS);
    expect(long?.shape).not.toBe(short?.shape);
  });

  it("a reversal puts the exit and the next entry on one bar, sorted by time", () => {
    const got = markers(
      [
        trade({}),
        trade({
          direction: "short",
          entry_time: "2025-03-03T11:00:00Z",
          exit_time: "2025-03-03T11:00:00Z",
          exit_reason: "end_of_run",
        }),
      ],
      CHART,
      COLORS,
    );
    expect(got.map((m) => [m.time, m.shape])).toEqual([
      [T + H, "arrowUp"],
      [T + 2 * H, "circle"],
      [T + 2 * H, "arrowDown"],
      [T + 2 * H, "circle"],
    ]);
  });

  it("snaps to the bar holding the time on a higher timeframe (plan 1.8)", () => {
    const h4: Chart = {
      ...CHART,
      timeframe: "H4",
      to: T + 8 * H,
      bars: {
        ...CHART.bars,
        time: [T, T + 4 * H],
        open: [1, 1],
        high: [1, 1],
        low: [1, 1],
        close: [1, 1],
      },
    };
    const got = markers([trade({ exit_time: "2025-03-03T14:30:00Z" })], h4, COLORS);
    expect(got.map((m) => m.time)).toEqual([T, T + 4 * H]);
  });

  it("a time past the loaded range draws nothing", () => {
    const got = markers([trade({ exit_time: "2025-03-03T13:00:00Z" })], CHART, COLORS);
    expect(got.map((m) => m.shape)).toEqual(["arrowUp"]);
  });

  it("sorts trades given out of order", () => {
    const late = trade({ entry_time: "2025-03-03T11:00:00Z", exit_time: "2025-03-03T11:00:00Z" });
    const early = trade({ entry_time: "2025-03-03T09:00:00Z", exit_time: "2025-03-03T10:00:00Z" });
    expect(markers([late, early], CHART, COLORS).map((m) => m.time)).toEqual([
      T,
      T + H,
      T + 2 * H,
      T + 2 * H,
    ]);
  });

  it("no trades, no markers (AC-58)", () => {
    expect(markers([], CHART, COLORS)).toEqual([]);
  });
});

describe("tradeSegments", () => {
  it("a thin solid connector from the entry to the exit price (AC-30)", () => {
    expect(tradeSegments([trade({})], CHART, COLORS)).toEqual([
      { t1: T + H, p1: 1.2, t2: T + 2 * H, p2: 1.3, color: "#exit", dashed: false, width: 1 },
    ]);
  });

  it("a dashed loss and profit line from entry to exit when the trade has them (AC-31)", () => {
    const got = tradeSegments([trade({ initial_sl: 1.1, initial_tp: 1.4 })], CHART, COLORS);
    expect(got.slice(1)).toEqual([
      { t1: T + H, p1: 1.1, t2: T + 2 * H, p2: 1.1, color: "#loss", dashed: true },
      { t1: T + H, p1: 1.4, t2: T + 2 * H, p2: 1.4, color: "#profit", dashed: true },
    ]);
  });

  it("only the stop loss when there is no take profit", () => {
    const got = tradeSegments([trade({ initial_sl: 1.1 })], CHART, COLORS);
    expect(got.map((s) => s.color)).toEqual(["#exit", "#loss"]);
  });

  it("a trade wholly outside the loaded bars draws nothing", () => {
    const after = trade({ entry_time: "2025-03-03T13:00:00Z", exit_time: "2025-03-03T14:00:00Z" });
    const before = trade({ entry_time: "2025-03-03T05:00:00Z", exit_time: "2025-03-03T08:00:00Z" });
    expect(tradeSegments([after, before], CHART, COLORS)).toEqual([]);
  });

  it("a trade leaving the loaded bars is clipped to the last bar, keeping its lines (AC-30, AC-31)", () => {
    const got = tradeSegments(
      [trade({ exit_time: "2025-03-03T13:00:00Z", exit_price: 1.5, initial_sl: 1.1 })],
      CHART,
      COLORS,
    );
    // entry 10:00 at 1.2, exit 13:00 at 1.5: on the last bar (11:00) the line is at 1.3
    expect(got[0]).toMatchObject({ t1: T + H, t2: T + 2 * H, dashed: false });
    expect(got[0]?.p1).toBe(1.2);
    expect(got[0]?.p2).toBeCloseTo(1.3, 9);
    expect(got[1]).toMatchObject({ t1: T + H, t2: T + 2 * H, p1: 1.1, color: "#loss" });
  });

  it("a trade entering before the loaded bars starts on the first bar", () => {
    const got = tradeSegments(
      [
        trade({
          entry_time: "2025-03-03T07:00:00Z",
          entry_price: 1.0,
          exit_time: "2025-03-03T10:00:00Z",
          exit_price: 1.3,
          initial_tp: 1.4,
        }),
      ],
      CHART,
      COLORS,
    );
    expect(got[0]).toMatchObject({ t1: T, t2: T + H, p2: 1.3 });
    expect(got[0]?.p1).toBeCloseTo(1.2, 9);
    expect(got[1]).toMatchObject({ t1: T, t2: T + H, p1: 1.4, p2: 1.4, color: "#profit" });
  });

  it("a trade spanning the whole loaded range runs from the first to the last bar", () => {
    const got = tradeSegments(
      [
        trade({
          entry_time: "2025-03-03T07:00:00Z",
          entry_price: 1.0,
          exit_time: "2025-03-03T15:00:00Z",
          exit_price: 1.8,
          initial_sl: 0.9,
        }),
      ],
      CHART,
      COLORS,
    );
    expect(got.map((s) => [s.t1, s.t2])).toEqual([
      [T, T + 2 * H],
      [T, T + 2 * H],
    ]);
    expect(got[0]?.p1).toBeCloseTo(1.2, 9);
    expect(got[0]?.p2).toBeCloseTo(1.4, 9);
  });
});
