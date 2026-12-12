import { describe, expect, it } from "vitest";
import type { Chart } from "@/api/queries";
import { elementColor, elementDrawings, tooltipLines } from "./elements";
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
    expect(elementDrawings(line, 0, COLORS, 10, 30)).toEqual([
      {
        type: "line",
        data: [
          { time: 10, value: 1.5 },
          { time: 20, value: 1.6 },
        ],
        options: { color: "#e1", lineWidth: 1.5, lineStyle: 0, lineType: 0 },
      },
    ]);
    const [drawn] = elementDrawings(level, 2, COLORS, 10, 30);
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
    const drawings = elementDrawings(e, 1, COLORS, 10, 40);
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
    expect(elementDrawings(e, 0, COLORS, 10, 50)).toEqual([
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
    const [, final] = elementDrawings(e, 0, COLORS, 10, 30);
    expect(final).toEqual({
      type: "zone",
      color: "#e1",
      dashed: true,
      rects: [{ t1: 10, t2: 20, low: 1, high: 2 }],
    });
  });

  it("AC-33, 6.8: every marker is a dot at its value", () => {
    const e: Element = {
      name: "m",
      kind: "marker",
      has_final: false,
      used: { time: [10, 10], value: [1.1, 1.2], text: ["a", null] },
      final: none,
    };
    expect(elementDrawings(e, 3, COLORS, 10, 20)).toEqual([
      {
        type: "dots",
        color: "#e4",
        dots: [
          { time: 10, price: 1.1 },
          { time: 10, price: 1.2 },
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
    expect(elementDrawings(e, 0, COLORS, 10, 20)).toEqual([
      { type: "dots", color: "#e1", dots: [{ time: 10, price: 1.1 }] },
      {
        type: "dots",
        color: "#e1",
        hollow: true,
        dots: [{ time: 10, price: 1.15 }],
      },
    ]);
  });
});

/** One edge row of a line or level: `{ used, final }`, each at most one row (AC-95). */
function edge(
  used: [number, number | null] | null,
  final: [number, number | null] | null = null,
): NonNullable<Element["before"]> {
  const row = (r: [number, number | null] | null) =>
    r ? { time: [r[0]], value: [r[1]] } : { time: [], value: [] };
  return { used: row(used), final: row(final) };
}

const NO_EDGE = edge(null);

function line(
  used: Element["used"],
  before: Element["before"],
  after: Element["after"],
  more: Partial<Element> = {},
): Element {
  return { name: "l", kind: "line", has_final: false, used, final: none, before, after, ...more };
}

const lineData = (e: Element, first: number, end: number) =>
  elementDrawings(e, 0, COLORS, first, end).map((d) => (d.type === "line" ? d.data : null));

describe("elementDrawings at the range's edges (AC-96, D-8)", () => {
  it("a line is cut at the first and the last loaded bar, interpolated in time", () => {
    // Before (0, 1) to the first value (20, 2): at 10, 1 + 1 * 10/20 = 1.5.
    // The last value (30, 2.5) to after (50, 3.5): at 40, 2.5 + 1 * 10/20 = 3.
    const e = line({ time: [20, 30], value: [2, 2.5] }, edge([0, 1]), edge([50, 3.5]));
    expect(lineData(e, 10, 40)).toEqual([
      [
        { time: 10, value: 1.5 },
        { time: 20, value: 2 },
        { time: 30, value: 2.5 },
        { time: 40, value: 3 },
      ],
    ]);
  });

  it("a line with no value in range runs from before to after", () => {
    // (0, 1) to (100, 3): at 25, 1 + 2 * 25/100 = 1.5; at 75, 1 + 2 * 75/100 = 2.5.
    const e = line({ time: [], value: [] }, edge([0, 1]), edge([100, 3]));
    expect(lineData(e, 25, 75)).toEqual([
      [
        { time: 25, value: 1.5 },
        { time: 75, value: 2.5 },
      ],
    ]);
    // One loaded bar: one point, never two at one time (plan 1.3).
    expect(lineData(e, 25, 25)).toEqual([[{ time: 25, value: 1.5 }]]);
  });

  it("6.25: no value before starts at the first value in range; no value after ends at the last", () => {
    // The last value (30, 3) to after (50, 4): at 40, 3 + 1 * 10/20 = 3.5.
    const noBefore = line({ time: [20, 30], value: [2, 3] }, NO_EDGE, edge([50, 4]));
    expect(lineData(noBefore, 10, 40)).toEqual([
      [
        { time: 20, value: 2 },
        { time: 30, value: 3 },
        { time: 40, value: 3.5 },
      ],
    ]);
    const noAfter = line({ time: [20, 30], value: [2, 3] }, edge([0, 1]), NO_EDGE);
    expect(lineData(noAfter, 10, 40)).toEqual([
      [
        { time: 10, value: 1.5 },
        { time: 20, value: 2 },
        { time: 30, value: 3 },
      ],
    ]);
    // Only a value before and none after: nothing in range to draw.
    expect(lineData(line({ time: [], value: [] }, edge([0, 1]), NO_EDGE), 10, 40)).toEqual([[]]);
  });

  it("a value already on the first or the last loaded bar adds no edge point (plan 1.3)", () => {
    const e = line({ time: [10, 40], value: [2, 3] }, edge([0, 1]), edge([50, 4]));
    expect(lineData(e, 10, 40)).toEqual([
      [
        { time: 10, value: 2 },
        { time: 40, value: 3 },
      ],
    ]);
  });

  it("6.26: a removed final edge value adds no point, so the final line breaks up to its value", () => {
    const e = line({ time: [20], value: [2] }, edge([0, 1], [0, null]), edge([50, 4], [50, null]), {
      has_final: true,
      final: { time: [20, 30], value: [2.2, 2.4] },
    });
    // Used: (0, 1)-(20, 2) at 10 is 1.5; (20, 2)-(50, 4) at 40 is 2 + 2 * 20/30 = 10/3.
    const [used, final] = lineData(e, 10, 40);
    expect(used).toEqual([
      { time: 10, value: 1.5 },
      { time: 20, value: 2 },
      { time: 40, value: 2 + (2 * 20) / 30 },
    ]);
    expect(final).toEqual([
      { time: 20, value: 2.2 },
      { time: 30, value: 2.4 },
    ]);
  });

  it("final values follow the same rules from their own edges", () => {
    const e = line({ time: [20], value: [2] }, edge([0, 1], [0, 3]), NO_EDGE, {
      has_final: true,
      final: { time: [20], value: [4] },
    });
    // Final (0, 3) to (20, 4): at 10, 3 + 1 * 10/20 = 3.5.
    expect(lineData(e, 10, 40)[1]).toEqual([
      { time: 10, value: 3.5 },
      { time: 20, value: 4 },
    ]);
  });

  it("a level holds before from the first loaded bar and its last value to the last", () => {
    const level = (used: Element["used"], before: Element["before"]) =>
      line(used, before, edge([50, 9]), { kind: "level" });
    expect(lineData(level({ time: [20], value: [2] }, edge([0, 1])), 10, 40)).toEqual([
      [
        { time: 10, value: 1 },
        { time: 20, value: 2 },
        { time: 40, value: 2 },
      ],
    ]);
    // 6.25: nothing before; nothing in range holds `before` across.
    expect(lineData(level({ time: [20], value: [2] }, NO_EDGE), 10, 40)).toEqual([
      [
        { time: 20, value: 2 },
        { time: 40, value: 2 },
      ],
    ]);
    expect(lineData(level({ time: [], value: [] }, edge([0, 1])), 10, 40)).toEqual([
      [
        { time: 10, value: 1 },
        { time: 40, value: 1 },
      ],
    ]);
  });

  it("a zone starts at the first loaded bar with before; a removed final before is a gap", () => {
    const zoneEdge = (low: number | null, high: number | null) => ({
      used: { time: [0], low: [1], high: [2] },
      final: { time: [0], low: [low], high: [high] },
    });
    const e: Element = {
      name: "z",
      kind: "zone",
      has_final: true,
      used: { time: [20, 30], low: [1, 3], high: [2, 4] },
      final: { time: [30], low: [3], high: [4] },
      before: zoneEdge(null, null),
      after: { used: { time: [], low: [], high: [] }, final: { time: [], low: [], high: [] } },
    };
    const [used, final] = elementDrawings(e, 0, COLORS, 10, 40);
    expect(used).toMatchObject({
      rects: [
        { t1: 10, t2: 30, low: 1, high: 2 },
        { t1: 30, t2: 40, low: 3, high: 4 },
      ],
    });
    expect(final).toMatchObject({ rects: [{ t1: 30, t2: 40, low: 3, high: 4 }] });
    // Nothing in range: the before value from the first loaded bar to the last.
    const empty = { time: [], low: [], high: [] };
    const held = { ...e, used: empty, final: empty, before: zoneEdge(5, 6) };
    const [heldUsed, heldFinal] = elementDrawings(held, 0, COLORS, 10, 40);
    expect(heldUsed).toMatchObject({ rects: [{ t1: 10, t2: 40, low: 1, high: 2 }] });
    expect(heldFinal).toMatchObject({ rects: [{ t1: 10, t2: 40, low: 5, high: 6 }] });
  });
});

describe("tooltipLines", () => {
  const marker = (
    name: string,
    used: Element["used"],
    final: Element["final"] = none,
  ): Element => ({
    name,
    kind: "marker",
    has_final: final.time.length > 0,
    used,
    final,
  });
  const close = marker("Daily close", {
    time: [10, 20, 30],
    value: [1.08, 1.0812345, 1.09],
    text: [null, "True", ""],
  });

  it("AC-90, 6.19: a used value is its name and value in the digits; a null text adds nothing", () => {
    expect(tooltipLines([close], new Set(), 10, 5, "final")).toEqual(["Daily close · 1.08000"]);
  });

  it("AC-90: a text is added after the value; an empty one is not (6.19)", () => {
    expect(tooltipLines([close], new Set(), 20, 5, "final")).toEqual([
      "Daily close · 1.08123 · True",
    ]);
    expect(tooltipLines([close], new Set(), 30, 3, "final")).toEqual(["Daily close · 1.090"]);
  });

  it("AC-90: a final ring names the final value, in the given language, after the used one", () => {
    const e = marker(
      "Peak",
      { time: [10], value: [1.1], text: ["peak 5"] },
      { time: [10, 20], value: [1.105, null], text: ["moved", null] },
    );
    expect(tooltipLines([e], new Set(), 10, 5, "итог")).toEqual([
      "Peak · 1.10000 · peak 5",
      "Peak (итог) · 1.10500 · moved",
    ]);
    // A removed final value draws nothing, so it has no line (AC-34).
    expect(tooltipLines([e], new Set(), 20, 5, "final")).toEqual([]);
  });

  it("6.24: two elements on one bar give a line each, in declaration order", () => {
    const peak = marker("Peak", { time: [20], value: [1.2], text: [null] });
    expect(tooltipLines([peak, close], new Set(), 20, 2, "final")).toEqual([
      "Peak · 1.20",
      "Daily close · 1.08 · True",
    ]);
  });

  it("AC-91: a hidden element has no line", () => {
    const peak = marker("Peak", { time: [20], value: [1.2], text: [null] });
    expect(tooltipLines([peak, close], new Set(["element:Daily close"]), 20, 2, "final")).toEqual([
      "Peak · 1.20",
    ]);
  });

  it("AC-91: a bar with no marker, and line, level and zone elements, give no lines", () => {
    const level: Element = {
      name: "Pivot",
      kind: "level",
      has_final: false,
      used: { time: [10], value: [1.1] },
      final: none,
    };
    expect(tooltipLines([close, level], new Set(), 15, 5, "final")).toEqual([]);
    expect(tooltipLines([level], new Set(), 10, 5, "final")).toEqual([]);
  });
});
