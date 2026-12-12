import { describe, expect, it } from "vitest";
import {
  gapLength,
  grouped,
  orDash,
  pct,
  plain2,
  signedPct,
  signedPoints,
  signedR,
  signedUsd,
  signOf,
} from "./format";

// B2-run-panels AC-10, AC-17
describe("gapLength", () => {
  it("words minutes, hours and past a day as AC-10 does", () => {
    expect(gapLength(46)).toBe("46 m");
    expect(gapLength(48)).toBe("48 m");
    expect(gapLength(125)).toBe("2 h 05 m");
    expect(gapLength(1565)).toBe("26 h 05 m");
    expect(gapLength(60)).toBe("1 h 00 m");
  });
});

describe("number formats", () => {
  it("B6-crowded-markers AC-12: counts group thousands with a comma and carry no sign", () => {
    expect(grouped(65917)).toBe("65,917");
    expect(grouped(1234567)).toBe("1,234,567");
    expect(grouped(7)).toBe("7");
    expect(grouped(0)).toBe("0");
  });

  it("signs USD and points, with grouped thousands and a real minus", () => {
    expect(signedUsd(4872.6)).toBe("+4,872.60");
    expect(signedUsd(-1184.2)).toBe("−1,184.20");
    expect(signedUsd(0)).toBe("0.00");
    expect(signedUsd(-0.001)).toBe("0.00");
    expect(signedPoints(5231)).toBe("+5,231");
    expect(signedPoints(-404)).toBe("−404");
  });

  it("shows percentages with one decimal and R with two", () => {
    expect(pct(47.62)).toBe("47.6%");
    expect(signedPct(-2.8)).toBe("−2.8%");
    expect(signedR(0.21)).toBe("+0.21R");
    expect(signedR(-1)).toBe("−1.00R");
    expect(plain2(1.366)).toBe("1.37");
  });

  it("knows the sign a rounded value shows", () => {
    expect(signOf(0.004)).toBe(0);
    expect(signOf(-3)).toBe(-1);
    expect(signOf(3)).toBe(1);
  });

  it("shows a dash for a missing value", () => {
    expect(orDash(null, plain2)).toBe("—");
    expect(orDash(undefined, plain2)).toBe("—");
    expect(orDash(0, plain2)).toBe("0.00");
  });
});
