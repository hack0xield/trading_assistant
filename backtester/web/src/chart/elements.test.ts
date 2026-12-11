import { describe, expect, it } from "vitest";
import type { Chart } from "@/api/queries";
import { elementColor, elementDrawings } from "./elements";
import type { ChartColors } from "./series";

const COLORS = {
  elements: ["#e1", "#e2", "#e3", "#e4", "#e5"],
} as ChartColors;
type Element = Chart["elements"][number];

const none = { time: [] };

describe("elementColor", () => {
  it("AC-33, 6.13: element 1 to 5 by declaration order, then from 1 again", () => {
    expect([0, 1, 4, 5, 6, 10].map((i) => elementColor(i, COLORS))).toEqual([
      "#e1",
      "#e2",
      "#e5",
      "#e1",
      "#e2",
      "#e1",
    ]);
  });
});

describe("elementDrawings", () => {
  it("AC-33: a line is solid 1.5 px, a level solid 1 px in steps", () => {
    const line: Element = {
      name: "ma",
      kind: "line",
      has_final: false,
      used: { time: [10, 20], value: [1.5, 1.6] },
      final: none,
    };
    const level: Element = { ...line, name: "lvl", kind: "level" };
    expect(elementDrawings(line, 0, COLORS, 30)).toEqual([
      {
        type: "line",
        data: [
          { time: 10, value: 1.5 },
          { time: 20, value: 1.6 },
        ],
        options: { color: "#e1", lineWidth: 1.5, lineStyle: 0, lineType: 0 },
      },
    ]);
    const [drawn] = elementDrawings(level, 2, COLORS, 30);
    expect(drawn).toMatchObject({
      options: { color: "#e3", lineWidth: 1, lineStyle: 0, lineType: 1 },
    });
  });

  it("AC-34: final values are dashed 1 px in the colour, a removed value a break", () => {
    const e: Element = {
      name: "ma",
      kind: "line",
      has_final: true,
      used: { time: [10, 20, 30], value: [1, 2, 3] },
      final: { time: [10, 20, 30], value: [1, null, 3] },
    };
    const drawings = elementDrawings(e, 1, COLORS, 40);
    expect(drawings).toHaveLength(2);
    expect(drawings[1]).toEqual({
      type: "line",
      data: [{ time: 10, value: 1 }, { time: 20 }, { time: 30, value: 3 }],
      options: { color: "#e2", lineWidth: 1, lineStyle: 2, lineType: 0 },
    });
  });

  it("AC-33: a zone holds until the next value, the last until the end, equal neighbours merge", () => {
    const e: Element = {
      name: "z",
      kind: "zone",
      has_final: false,
      used: { time: [10, 20, 30, 40], low: [1, 1, 2, 2], high: [3, 3, 4, 5] },
      final: none,
    };
    expect(elementDrawings(e, 0, COLORS, 50)).toEqual([
      {
        type: "zone",
        color: "#e1",
        dashed: false,
        rects: [
          { t1: 10, t2: 30, low: 1, high: 3 },
          { t1: 30, t2: 40, low: 2, high: 4 },
          { t1: 40, t2: 50, low: 2, high: 5 },
        ],
      },
    ]);
  });

  it("AC-34: a zone's final values are a dashed edge and a removed one a gap", () => {
    const e: Element = {
      name: "z",
      kind: "zone",
      has_final: true,
      used: { time: [10], low: [1], high: [2] },
      final: { time: [10, 20], low: [1, null], high: [2, null] },
    };
    const [, final] = elementDrawings(e, 0, COLORS, 30);
    expect(final).toEqual({
      type: "zone",
      color: "#e1",
      dashed: true,
      rects: [{ t1: 10, t2: 20, low: 1, high: 2 }],
    });
  });

  it("AC-33, 6.8: every marker is a dot at its value with its text", () => {
    const e: Element = {
      name: "m",
      kind: "marker",
      has_final: false,
      used: { time: [10, 10], value: [1.1, 1.2], text: ["a", null] },
      final: none,
    };
    expect(elementDrawings(e, 3, COLORS, 20)).toEqual([
      {
        type: "dots",
        color: "#e4",
        dots: [
          { time: 10, price: 1.1, text: "a" },
          { time: 10, price: 1.2, text: "" },
        ],
      },
    ]);
  });

  it("AC-34: a marker's final values are hollow rings in its colour; a removed one draws nothing", () => {
    const e: Element = {
      name: "m",
      kind: "marker",
      has_final: true,
      used: { time: [10], value: [1.1], text: ["a"] },
      final: { time: [10, 12], value: [1.15, null], text: [null, null] },
    };
    expect(elementDrawings(e, 0, COLORS, 20)).toEqual([
      { type: "dots", color: "#e1", dots: [{ time: 10, price: 1.1, text: "a" }] },
      {
        type: "dots",
        color: "#e1",
        hollow: true,
        dots: [{ time: 10, price: 1.15, text: "" }],
      },
    ]);
  });
});
