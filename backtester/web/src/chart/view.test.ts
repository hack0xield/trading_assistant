import { describe, expect, it } from "vitest";
import { indexTime, rowTarget, tradeTarget } from "./range";
import { type Bars, barView, timeIndex, ViewTracker } from "./view";

const T0 = 1740960000; // 2025-03-03 00:00 UTC, a Monday
const H = 3600;
const hours = (n: number): Bars => ({
  times: Array.from({ length: n }, (_, i) => T0 + i * H),
  seconds: H,
});
const minutes5 = (n: number): Bars => ({
  times: Array.from({ length: n }, (_, i) => T0 + i * 300),
  seconds: 300,
});
// The whole period: 2025-03-03 00:00 to 2025-03-07 00:00 (96 hours).
const WHOLE: [number, number] = [T0, T0 + 96 * H];

describe("timeIndex", () => {
  // Friday 21:00 and 22:00, then Monday 00:00 and 01:00: a weekend gap between bars 1 and 2.
  const FRI = T0 - 3 * 86400 + 21 * H;
  const gap = [FRI, FRI + H, T0, T0 + H];

  it("AC-93: a bar time is its index, a time between bars is interpolated across the gap", () => {
    expect(timeIndex(gap, FRI + H, H)).toBe(1);
    expect(timeIndex(gap, T0 + H, H)).toBe(3);
    // Saturday 00:00 is 2 h into the 50 h from Friday 22:00 to Monday 00:00.
    expect(timeIndex(gap, FRI + 3 * H, H)).toBeCloseTo(1 + 2 / 50, 12);
    expect(timeIndex(gap, FRI + 30 * 60, H)).toBe(0.5);
  });

  it("AC-93: past either end it counts whole bars, and an empty set gives 0", () => {
    expect(timeIndex(gap, FRI - 5 * H, H)).toBe(-5);
    expect(timeIndex(gap, T0 + 3.5 * H, H)).toBe(5.5);
    expect(timeIndex([], T0, H)).toBe(0);
  });

  it("AC-93: it is the inverse of indexTime, so a placed view reads back as the same times", () => {
    for (const i of [-7.25, 0, 0.4, 1.5, 2.75, 3, 9.5]) {
      expect(timeIndex(gap, indexTime(gap, i, H), H)).toBeCloseTo(i, 12);
    }
  });
});

describe("barView", () => {
  // Two weeks of weekday H1 bars from Monday 2025-02-24 00:00 UTC; each Friday's last bar opens
  // at 21:00, and the next bar is Monday's 00:00.
  const MON = 1740355200;
  const at = (day: number, hour: number) => MON + day * 86400 + hour * H;
  const bars = Array.from({ length: 14 * 24 }, (_, i) => MON + i * H).filter((t) => {
    const day = Math.floor((t - MON) / 86400) % 7;
    const hour = ((t - MON) / H) % 24;
    return day < 4 || (day === 4 && hour < 22);
  });
  // The run's bars (`runSpan`): the first bar's open to the last one's close, Friday 2025-03-07
  // 22:00.
  const span: [number, number] = [MON, at(11, 22)];
  const view = (t: ReturnType<typeof rowTarget>) => barView(bars, H, t, span);

  it("AC-4: a mid-week row shows 10 H1 bars on each side", () => {
    // Wednesday 12:00: 02:00 to 22:00.
    expect(view(rowTarget(at(2, 12), H))).toEqual([at(2, 2), at(2, 22)]);
  });

  it("AC-5: a row at Friday 22:00 counts back from Friday 21:00 and on from Monday 00:00", () => {
    expect(view(rowTarget(at(4, 22), H))).toEqual([at(4, 11), at(7, 10)]);
  });

  it("AC-4: a row at Monday's first bar counts the bars before it on Friday", () => {
    // Monday 00:00 back 10 bars: Friday 21:00 is 1, Friday 12:00 is 10.
    expect(view(rowTarget(at(7, 0), H))).toEqual([at(4, 12), at(7, 10)]);
  });

  it("AC-4: a trade pads half its span along the bars, past the weekend", () => {
    // Thursday 20:00 to Friday 20:00: half of 24 h is 12 bars. Right of Friday 20:00: Friday
    // 21:00 is 1, Monday 00:00 is 2, Monday 10:00 is 12.
    const trade = {
      entry_time: new Date(at(3, 20) * 1000).toISOString(),
      exit_time: new Date(at(4, 20) * 1000).toISOString(),
    };
    expect(view(tradeTarget(trade, H))).toEqual([at(3, 8), at(7, 10)]);
  });

  it("AC-6: a target 3 bars after the period start ends the view at the first bar", () => {
    expect(view(rowTarget(at(0, 3), H))).toEqual([MON, at(0, 13)]);
  });

  it("AC-6: a target 3 bars before the last bar ends the view at the last bar's close", () => {
    // Friday 2025-03-07 18:00; its last bar opens at 21:00.
    expect(view(rowTarget(at(11, 18), H))).toEqual([at(11, 8), at(11, 22)]);
  });
});

describe("ViewTracker", () => {
  it("AC-92: a wheel, then a reload at a new timeframe: the layout's change keeps the wheel's range", () => {
    const view = new ViewTracker(WHOLE);
    view.measure({ from: 0, to: 95 });
    view.input();
    // The wheel zoomed to H1 bars 40..60: 2025-03-04 16:00 to 2025-03-05 12:00.
    expect(view.onLogical({ from: 40, to: 60 }, hours(96))).toEqual({
      user: [T0 + 40 * H, T0 + 60 * H],
      zoomed: true,
      clamped: false,
    });
    // The reload lands within the second: new M5 bars, and the layout reports the old indexes.
    const m5 = minutes5(1000);
    view.programmatic(() => view.onLogical({ from: 40, to: 60 }, m5));
    expect(view.onLogical({ from: 40, to: 60 }, m5)).toEqual({
      place: [T0 + 40 * H, T0 + 60 * H],
    });
    expect(view.wanted).toEqual([T0 + 40 * H, T0 + 60 * H]);
  });

  it("AC-92: a change made inside a programmatic change is nothing to act on", () => {
    const view = new ViewTracker(WHOLE);
    view.input();
    const inside = view.programmatic(() => view.onLogical({ from: 3, to: 9 }, hours(96)));
    expect(inside).toBeNull();
    expect(view.wanted).toEqual(WHOLE);
  });

  it("AC-28: a layout change after setData puts the wanted range back", () => {
    const view = new ViewTracker(WHOLE);
    view.programmatic(() => "setData");
    expect(view.onLogical({ from: 10, to: 50 }, hours(96))).toEqual({ place: WHOLE });
    expect(view.wanted).toEqual(WHOLE);
  });

  it("AC-28: an input before the last programmatic change does not make the change the user's", () => {
    const view = new ViewTracker(WHOLE);
    view.input();
    view.programmatic(() => "setVisibleRange");
    expect(view.onLogical({ from: 10, to: 50 }, hours(96))).toEqual({ place: WHOLE });
  });

  it("AC-28: a pan past the loaded range gives times past its ends, one bar a step", () => {
    const view = new ViewTracker(WHOLE);
    view.measure({ from: 0, to: 10 });
    view.input();
    // Ten bars, five of them before the first loaded bar.
    expect(view.onLogical({ from: -5, to: 5 }, hours(96))).toEqual({
      user: [T0 - 5 * H, T0 + 5 * H],
      zoomed: false,
      clamped: false,
    });
    // Kinetic scroll goes on after the release, with no new input: still the user's.
    expect(view.onLogical({ from: -8, to: 2 }, hours(96))).toEqual({
      user: [T0 - 8 * H, T0 + 2 * H],
      zoomed: false,
      clamped: false,
    });
  });

  it("AC-67: a wheel zoom-out past the whole period shows the whole period", () => {
    const view = new ViewTracker(WHOLE);
    view.measure({ from: 0, to: 95 });
    view.input();
    // 200 bars: 2025-03-01 22:00 to 2025-03-10 06:00, wider than 96 h × 1.02.
    expect(view.onLogical({ from: -50, to: 150 }, hours(96))).toEqual({
      user: WHOLE,
      zoomed: true,
      clamped: true,
    });
    expect(view.wanted).toEqual(WHOLE);
  });

  it("AC-67: a view 2 % wider than the whole period is rounding, not a zoom-out", () => {
    const view = new ViewTracker(WHOLE);
    view.input();
    // 97 hours: 96 × 1.02 = 97.92 hours is the limit.
    const change = view.onLogical({ from: -0.5, to: 96.5 }, hours(96));
    expect(change).toEqual({ user: [T0 - 0.5 * H, T0 + 96.5 * H], zoomed: false, clamped: false });
  });

  it("6.16: with no loaded bars a user's change has no times and keeps the wanted range", () => {
    const view = new ViewTracker(WHOLE);
    view.input();
    expect(view.onLogical({ from: 0, to: 1 }, { times: [], seconds: H })).toBeNull();
    expect(view.wanted).toEqual(WHOLE);
  });

  const target = { from: T0 + 48 * H, to: T0 + 48 * H, pad: 10 * H };

  it("AC-8, AC-12: a waiting jump stays through a reload and the layout's change after it", () => {
    const view = new ViewTracker(WHOLE);
    view.pending = target;
    view.placed = target;
    view.input();
    view.programmatic(() => view.onLogical({ from: 10, to: 50 }, hours(96)));
    expect(view.onLogical({ from: 12, to: 52 }, hours(96))).toEqual({ place: WHOLE });
    expect(view.pending).toEqual(target);
    expect(view.placed).toEqual(target);
  });

  it("AC-11: a pan after an input drops the waiting jump and ends the placed one", () => {
    const view = new ViewTracker(WHOLE);
    view.pending = target;
    view.placed = target;
    view.input();
    expect(view.onLogical({ from: 10, to: 50 }, hours(96))).toMatchObject({ zoomed: false });
    expect(view.pending).toBeNull();
    expect(view.placed).toBeNull();
  });

  it("AC-11: a programmatic move drops the jump only when told", () => {
    const view = new ViewTracker(WHOLE);
    view.pending = target;
    view.placed = target;
    view.programmatic(() => "setVisibleLogicalRange");
    expect(view.pending).toEqual(target);
    expect(view.placed).toEqual(target);
    view.drop();
    expect(view.pending).toBeNull();
    expect(view.placed).toBeNull();
  });

  it("a programmatic change that throws still ends the programmatic state", () => {
    const view = new ViewTracker(WHOLE);
    expect(() =>
      view.programmatic(() => {
        throw new Error("no bars");
      }),
    ).toThrow("no bars");
    view.input();
    expect(view.onLogical({ from: 0, to: 10 }, hours(96))).toMatchObject({
      user: [T0, T0 + 10 * H],
    });
  });
});
