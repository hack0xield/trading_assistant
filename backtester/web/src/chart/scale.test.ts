import { describe, expect, it } from "vitest";
import type { Chart } from "@/api/queries";
import type { Drawing, LineDrawing } from "./elements";
import { autoRange, clampFactor, clampPan, formatFactor, priceFactor, zoomFactor } from "./scale";

const T0 = 1740960000; // 2025-03-03 00:00 UTC
const H = 3600;
// Four H1 bars, lows 1.0400–1.0430, highs 1.0450–1.0480.
const BARS: Chart["bars"] = {
  time: [T0, T0 + H, T0 + 2 * H, T0 + 3 * H],
  open: [1.041, 1.042, 1.043, 1.044],
  high: [1.045, 1.046, 1.047, 1.048],
  low: [1.04, 1.041, 1.042, 1.043],
  close: [1.042, 1.043, 1.044, 1.045],
};
const options = { color: "#000", lineWidth: 1 as const, lineStyle: 0, lineType: 0 };
const line = (data: LineDrawing["data"], lineType = 0): LineDrawing => ({
  type: "line",
  data,
  options: { ...options, lineType },
});
const at = (t: number) => t as LineDrawing["data"][number]["time"];

describe("autoRange", () => {
  it("AC-79: the visible candles' lows and highs, not those outside [from, to]", () => {
    expect(autoRange(BARS, [], T0 + H, T0 + 2 * H)).toEqual({ min: 1.041, max: 1.047 });
  });

  it("AC-79, AC-80: a zone above the candles widens the range, hidden or shown", () => {
    // autoRange takes no hidden set: the legend's hidden rows count like shown ones (D-6).
    const zone: Drawing = {
      type: "zone",
      rects: [{ t1: T0 - 10 * H, t2: T0 + 10 * H, low: 1.05, high: 1.06 }],
      color: "#000",
      dashed: false,
    };
    expect(autoRange(BARS, [zone], T0 + H, T0 + 2 * H)).toEqual({ min: 1.041, max: 1.06 });
  });

  it("AC-79: a zone that ends before the range or starts after it does not count", () => {
    const zone: Drawing = {
      type: "zone",
      rects: [
        { t1: T0 - 10 * H, t2: T0, low: 1.05, high: 1.06 },
        { t1: T0 + 3 * H, t2: T0 + 9 * H, low: 1.0, high: 1.01 },
      ],
      color: "#000",
      dashed: false,
    };
    expect(autoRange(BARS, [zone], T0 + H, T0 + 2 * H)).toEqual({ min: 1.041, max: 1.047 });
  });

  it("AC-79: a marker below the candles widens the range; one outside it does not", () => {
    const dots: Drawing = {
      type: "dots",
      dots: [
        { time: T0 + 2 * H, price: 1.03 },
        { time: T0 + 3 * H, price: 1.0 },
      ],
      color: "#000",
      hollow: true,
    };
    expect(autoRange(BARS, [dots], T0 + H, T0 + 2 * H)).toEqual({ min: 1.03, max: 1.047 });
  });

  it("AC-79: a line crossing the range counts its values at from and to, interpolated in time", () => {
    // 1.00 at T0 - 2 h to 1.10 at T0 + 8 h: 1.03 at T0 + 1 h and 1.04 at T0 + 2 h.
    const rising = line([
      { time: at(T0 - 2 * H), value: 1.0 },
      { time: at(T0 + 8 * H), value: 1.1 },
    ]);
    const r = autoRange(BARS, [rising], T0 + H, T0 + 2 * H);
    expect(r?.min).toBeCloseTo(1.03, 12);
    expect(r?.max).toBe(1.047);
  });

  it("AC-79: a level holds its value up to its next one", () => {
    const level = line(
      [
        { time: at(T0 - 2 * H), value: 1.09 },
        { time: at(T0 + 8 * H), value: 1.0 },
      ],
      1,
    );
    expect(autoRange(BARS, [level], T0 + H, T0 + 2 * H)).toEqual({ min: 1.041, max: 1.09 });
  });

  it("AC-79: a line's points in the range count, a whitespace point breaks the line", () => {
    const broken = line([
      { time: at(T0 - 2 * H), value: 0.9 },
      { time: at(T0) },
      { time: at(T0 + 2 * H), value: 1.05 },
      { time: at(T0 + 9 * H), value: 1.2 },
    ]);
    // 1.05 at T0 + 2 h is a point; from 1.05 to 1.20 over 7 h, the end T0 + 2 h is that point.
    expect(autoRange(BARS, [broken], T0 + H, T0 + 2 * H)).toEqual({ min: 1.041, max: 1.05 });
  });

  it("nothing in the range gives null", () => {
    expect(autoRange(BARS, [], T0 + 5 * H, T0 + 6 * H)).toBeNull();
    expect(autoRange({ ...BARS, time: [], low: [], high: [] }, [], T0, T0 + H)).toBeNull();
  });
});

describe("formatFactor", () => {
  it.each([
    [1, "1.0"],
    [3.24, "3.2"],
    [0.24, "0.2"],
    [9.94, "9.9"],
    // 9.96 rounds to 10.0, which is 10 and up: a whole number.
    [9.96, "10"],
    [10, "10"],
    [999.6, "1,000"],
    [1234.4, "1,234"],
    [1234567, "1,234,567"],
  ])("AC-81, plan 1.5 (a): %s gives %s", (f, text) => {
    expect(formatFactor(f)).toBe(text);
  });
});

describe("zoomFactor", () => {
  it("AC-81, D-7: the whole period over the visible span; the whole period is 1", () => {
    expect(zoomFactor([0, 100], [25, 75])).toBe(2);
    expect(zoomFactor([0, 100], [0, 100])).toBe(1);
    expect(zoomFactor([0, 100], [40, 41])).toBe(100);
  });
});

describe("priceFactor", () => {
  it("AC-84: the auto range over the visible one; the auto range itself is 1", () => {
    const auto = { from: 100, to: 200 };
    expect(priceFactor(auto, { from: 120, to: 170 })).toBe(2);
    expect(priceFactor(auto, { from: 0, to: 400 })).toBe(0.25);
    expect(priceFactor(auto, auto)).toBe(1);
  });
});

describe("clampFactor", () => {
  const auto = { from: 100, to: 200 };

  it("AC-87: a factor within 0.25–10 is kept as it is", () => {
    const at10 = { from: 140, to: 150 };
    expect(clampFactor(at10, auto, 0.25, 10)).toBe(at10);
  });

  it("AC-87: a factor above 10 is held at 10 about the visible centre", () => {
    // 100 / 4 = 25: a span of 100 / 10 = 10 about 146.
    expect(clampFactor({ from: 144, to: 148 }, auto, 0.25, 10)).toEqual({ from: 141, to: 151 });
  });

  it("AC-87: a factor below 0.25 is held at 0.25 about the visible centre", () => {
    // 100 / 1000 = 0.1: a span of 100 / 0.25 = 400 about 500.
    expect(clampFactor({ from: 0, to: 1000 }, auto, 0.25, 10)).toEqual({ from: 300, to: 700 });
  });
});

describe("clampPan", () => {
  // Between the margins 100–170; the pane is 70 / 0.7 = 100 high, from 90 to 190.
  const visible = { from: 100, to: 170 };

  it("AC-88: candles below the pane pull it down until 5 % of the pane holds them", () => {
    // keep = min(60 - 50, 5) = 5: the pane's bottom goes to 55.
    expect(clampPan(visible, { min: 50, max: 60 })).toEqual({ from: 65, to: 135 });
  });

  it("AC-88: candles above the pane pull it up until 5 % of the pane holds them", () => {
    // keep 5: the pane's top goes to 305.
    expect(clampPan(visible, { min: 300, max: 400 })).toEqual({ from: 215, to: 285 });
  });

  it("AC-88: a range narrower than 5 % of the pane is kept whole", () => {
    // keep = 0.5: the pane's bottom goes to 88.5, the whole range inside.
    expect(clampPan(visible, { min: 88.5, max: 89 })).toEqual({ from: 98.5, to: 168.5 });
  });

  it("AC-88: candles in the pane, in its margin too, keep the view", () => {
    expect(clampPan(visible, { min: 95, max: 96 })).toBe(visible);
    expect(clampPan(visible, { min: 120, max: 130 })).toBe(visible);
  });

  it("6.21: no candles leave the drag free", () => {
    expect(clampPan(visible, null)).toBeNull();
  });
});
