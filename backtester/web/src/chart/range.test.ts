import { describe, expect, it } from "vitest";
import {
  barAt,
  CLOSED_REACH,
  highestSeconds,
  indexTime,
  jumpRange,
  needsLoad,
  type Range,
  requestRange,
  rowTarget,
  runSpan,
  type Step,
  stepTrade,
  tradeTarget,
} from "./range";

type Span = { entry_time: string; exit_time: string };
// The view ‹ or › sets from a panned view centred at `centre`.
const centreView = (trades: Span[], centre: number, dir: -1 | 1, bar: number) =>
  stepTrade(trades, [centre, centre], dir, bar, null)?.view ?? null;

describe("requestRange", () => {
  it("one visible width either side (AC-27)", () => {
    expect(requestRange([1000, 1600])).toEqual([400, 2200]);
  });
  it("rounds to whole seconds", () => {
    expect(requestRange([10.5, 20.5])).toEqual([0, 31]);
  });
});

describe("needsLoad", () => {
  it("false inside the loaded range after a pan", () => {
    expect(needsLoad([500, 900], [400, 1000], false)).toBe(false);
  });
  it("true when the view leaves the loaded range on either side", () => {
    expect(needsLoad([300, 900], [400, 1000], false)).toBe(true);
    expect(needsLoad([500, 1100], [400, 1000], false)).toBe(true);
  });
  it("true after a zoom even inside the loaded range (AC-28)", () => {
    expect(needsLoad([500, 900], [400, 1000], true)).toBe(true);
  });
});

describe("barAt", () => {
  const times = [100, 200, 300];
  it("the last bar at or before the time (plan 1.8)", () => {
    expect(barAt(times, 100)).toBe(100);
    expect(barAt(times, 250)).toBe(200);
    expect(barAt(times, 900)).toBe(300);
  });
  it("null before the first bar and with no bars", () => {
    expect(barAt(times, 99)).toBeNull();
    expect(barAt([], 5)).toBeNull();
  });
});

describe("tradeView", () => {
  const trade = (entry: string, exit: string) => ({ entry_time: entry, exit_time: exit });
  // 2025-03-03 10:00 = 1740996000
  const trades = [
    trade("2025-03-03T10:00:00Z", "2025-03-03T20:00:00Z"),
    trade("2025-03-04T10:00:00Z", "2025-03-04T10:30:00Z"),
    trade("2025-03-05T10:00:00Z", "2025-03-05T12:00:00Z"),
  ];
  const day = Date.parse("2025-03-04T10:00:00Z") / 1000;

  it("› goes to the first entry after the view's centre, with half the span either side", () => {
    const v = centreView(trades, day, 1, 3600);
    const entry = Date.parse("2025-03-05T10:00:00Z") / 1000;
    // span 2 h, half 1 h, below the 10-bar minimum of 10 h
    expect(v).toEqual([entry - 36000, entry + 7200 + 36000]);
  });

  it("‹ goes to the last exit before the centre; a long span pads half of itself", () => {
    const v = centreView(trades, day, -1, 60);
    const entry = Date.parse("2025-03-03T10:00:00Z") / 1000;
    expect(v).toEqual([entry - 18000, entry + 36000 + 18000]);
  });

  it("null when there is no such trade, for either direction", () => {
    expect(centreView(trades, Date.parse("2025-03-05T10:00:00Z") / 1000, 1, 60)).toBeNull();
    expect(centreView(trades, Date.parse("2025-03-03T10:00:00Z") / 1000, -1, 60)).toBeNull();
    expect(centreView([], day, 1, 60)).toBeNull();
  });
});

describe("tradeView stepping", () => {
  const at = (h: number) => `2025-03-03T${String(h).padStart(2, "0")}:00:00Z`;
  // trades close together: 1 h long, 2 h apart, and shorter than the 10-bar minimum pad
  const trades = [2, 4, 6, 8, 10].map((h) => ({ entry_time: at(h), exit_time: at(h + 1) }));
  const secs = (h: number) => Date.parse(at(h)) / 1000;

  it("pressing › repeatedly steps through consecutive trades one at a time", () => {
    let view: [number, number] = [secs(0), secs(1)];
    const entries: number[] = [];
    for (let i = 0; i < 5; i++) {
      const next = centreView(trades, (view[0] + view[1]) / 2, 1, 3600);
      if (next === null) break;
      view = next;
      // the view is centred on the trade: its centre is the trade's middle
      entries.push((view[0] + view[1]) / 2);
    }
    expect(entries).toEqual([2, 4, 6, 8, 10].map((h) => secs(h) + 1800));
    expect(centreView(trades, (view[0] + view[1]) / 2, 1, 3600)).toBeNull();
  });

  it("pressing ‹ repeatedly steps back through consecutive trades one at a time", () => {
    let view: [number, number] = [secs(11), secs(12)];
    const centres: number[] = [];
    for (let i = 0; i < 5; i++) {
      const prev = centreView(trades, (view[0] + view[1]) / 2, -1, 3600);
      if (prev === null) break;
      view = prev;
      centres.push((view[0] + view[1]) / 2);
    }
    expect(centres).toEqual([10, 8, 6, 4, 2].map((h) => secs(h) + 1800));
    expect(centreView(trades, (view[0] + view[1]) / 2, -1, 3600)).toBeNull();
  });
});

describe("stepTrade with equal times", () => {
  const iso = (s: number) => new Date(s * 1000).toISOString();
  const at = (hm: string) => Date.parse(`2025-03-03T${hm}:00Z`) / 1000;
  const mk = (a: number, b: number) => ({ entry_time: iso(a), exit_time: iso(b) });
  // A [08:00, 10:00], B and C zero-length at 10:00, D [14:00, 15:00]
  const trades = [
    mk(at("08:00"), at("10:00")),
    mk(at("10:00"), at("10:00")),
    mk(at("10:00"), at("10:00")),
    mk(at("14:00"), at("15:00")),
  ];
  // The chart timeframe of each press: the load after a press changes it (AC-9).
  const bars = [3600, 60, 300, 900, 3600, 60, 300];

  /** Presses `dir` from `view` up to `n` times; `round` is the chart's rounding of the set view. */
  const press = (view: Range, dir: -1 | 1, n: number, last: Step | null, round = 0) => {
    const seen: number[] = [];
    let step = last;
    let visible = view;
    for (let i = 0; i < n; i++) {
      const s = stepTrade(trades, visible, dir, bars[i % bars.length] as number, step);
      if (!s) break;
      seen.push(s.index);
      step = s;
      visible = [s.view[0] + round, s.view[1] - round];
    }
    return { seen, step, visible };
  };

  it("› then ‹ visit A, B, C, D once each while the chart timeframe changes", () => {
    const fwd = press([at("05:00"), at("07:00")], 1, 5, null);
    expect(fwd.seen).toEqual([0, 1, 2, 3]);
    expect(stepTrade(trades, fwd.visible, 1, 60, fwd.step)).toBeNull();
    const back = press(fwd.visible, -1, 5, fwd.step);
    expect(back.seen).toEqual([2, 1, 0]);
    expect(stepTrade(trades, back.visible, -1, 300, back.step)).toBeNull();
  });

  it("the chart's time rounding of a set view still counts as that view", () => {
    const back = press([at("16:00"), at("18:00")], -1, 5, null, 0.4);
    expect(back.seen).toEqual([3, 2, 1, 0]);
  });

  it("‹ from a panned view centred at 12:00 goes to C, the last of the equal exits, then B, A", () => {
    const back = press([at("11:00"), at("13:00")], -1, 5, null);
    expect(back.seen).toEqual([2, 1, 0]);
  });

  it("› from a panned view takes the first of equal entries", () => {
    expect(stepTrade(trades, [at("09:00"), at("09:30")], 1, 60, null)?.index).toBe(1);
  });

  it("a pan or zoom away from the set view uses the centre rule", () => {
    const b = stepTrade(trades, [at("09:00"), at("09:30")], 1, 60, null) as Step;
    // panned 5 min right of B's view: the first entry after 10:05 is D's
    expect(stepTrade(trades, [at("09:55"), at("10:15")], 1, 60, b)?.index).toBe(3);
    // zoomed out around the same centre
    const [v0, v1] = b.view;
    expect(stepTrade(trades, [v0 - 600, v1 + 600], 1, 60, b)?.index).toBe(3);
  });
});

describe("indexTime", () => {
  const times = [1000, 1060, 1120];
  it("reads the bar times inside the loaded bars, interpolating between them", () => {
    expect(indexTime(times, 1, 60)).toBe(1060);
    expect(indexTime(times, 0.5, 60)).toBe(1030);
  });
  it("extrapolates by whole bars past either end", () => {
    expect(indexTime(times, -2, 60)).toBe(880);
    expect(indexTime(times, 4, 60)).toBe(1240);
  });
});

describe("highestSeconds", () => {
  it("AC-3: the longest of the record's timeframes", () => {
    const record = { timeframe: "M1", timeframes: [{ timeframe: "M1" }, { timeframe: "H4" }] };
    expect(highestSeconds(record)).toBe(14_400);
  });
  it("AC-3: the record's timeframe when it has no timeframes", () => {
    expect(highestSeconds({ timeframe: "H1" })).toBe(3600);
    expect(highestSeconds({ timeframe: "M5", timeframes: null })).toBe(300);
    expect(highestSeconds({ timeframe: "M15", timeframes: [] })).toBe(900);
  });
});

describe("runSpan", () => {
  // A 2025-03-01..2025-06-30 run whose period starts on Friday 22:00 UTC, a closed market.
  const period = { start_utc: "2025-02-28T22:00:00Z", end_utc: "2025-06-30T21:00:00Z" };
  const T0 = 1740960000; // 2025-03-03 00:00 UTC, the first bar
  it("AC-6: the first bar's open to the last H1 bar's close, inside a period without bars at its ends", () => {
    const bars = { first_utc: "2025-03-03T00:00:00Z", last_utc: "2025-03-03T01:00:00Z" };
    expect(runSpan({ timeframe: "H1", period, bars })).toEqual([T0, T0 + 7200]);
  });
  it("AC-6: the last bar's close is of the record's lowest timeframe", () => {
    const bars = { first_utc: "2025-03-03T00:00:00Z", last_utc: "2025-03-03T01:00:00Z" };
    expect(runSpan({ timeframe: "M1", period, bars })).toEqual([T0, T0 + 3660]);
  });
  it("AC-6: a run with no bars spans its period", () => {
    const bars = { first_utc: null, last_utc: null };
    expect(runSpan({ timeframe: "H1", period, bars })).toEqual([
      T0 - 2 * 3600 - 2 * 86400,
      Date.parse(period.end_utc) / 1000,
    ]);
  });
});

describe("jump targets", () => {
  const iso = (s: number) => new Date(s * 1000).toISOString();
  it("AC-1: a row pads 10 bars of the highest timeframe", () => {
    expect(rowTarget(1_000_000, 3600)).toEqual({ from: 1_000_000, to: 1_000_000, pad: 36_000 });
    expect(rowTarget(1_000_000, 14_400).pad).toBe(144_000);
  });
  it("AC-2: a trade pads half its span, or 10 bars of the highest timeframe when longer", () => {
    const short = { entry_time: iso(1_000_000), exit_time: iso(1_007_200) };
    expect(tradeTarget(short, 3600)).toEqual({ from: 1_000_000, to: 1_007_200, pad: 36_000 });
    const long = { entry_time: iso(1_000_000), exit_time: iso(1_100_000) };
    expect(tradeTarget(long, 3600)).toEqual({ from: 1_000_000, to: 1_100_000, pad: 50_000 });
  });
  it("B6-one-paint AC-1: a short target loads 4 days past its padded target on each side", () => {
    expect(CLOSED_REACH).toBe(345_600);
    // Padded target 964,000–1,036,000: one width either side (72,000) is less than 4 days.
    expect(jumpRange({ from: 1_000_000, to: 1_000_000, pad: 36_000 })).toEqual([
      1_000_000 - 36_000 - CLOSED_REACH,
      1_000_000 + 36_000 + CLOSED_REACH,
    ]);
  });
  it("B6-one-paint AC-1: a long target loads one padded width on each side, as a view does", () => {
    const t = { from: 1_000_000, to: 2_000_000, pad: 500_000 };
    // Padded target 500,000–2,500,000, width 2,000,000: requestRange of that view.
    expect(jumpRange(t)).toEqual([-1_500_000, 4_500_000]);
    expect(jumpRange(t)).toEqual(requestRange([500_000, 2_500_000]));
  });
  it("B6-one-paint AC-1: rounds out to whole seconds", () => {
    expect(jumpRange({ from: 1_000_000, to: 1_000_001, pad: 0.5 })).toEqual([654_399, 1_345_602]);
  });
});
