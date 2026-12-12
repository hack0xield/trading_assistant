import type { LineData, LineWidth, UTCTimestamp, WhitespaceData } from "lightweight-charts";
import type { Chart } from "@/api/queries";
import type { ChartColors } from "./series";

export type Element = Chart["elements"][number];
type Columns = Element["used"];

// `LineStyle.Dashed` and `LineType.WithSteps` of lightweight-charts, as numbers so this module
// stays free of the library (it is tested without a canvas).
const DASHED = 2;
const STEPS = 1;
// The library types its widths as 1–4 but draws any number: AC-33 asks for 1.5 px.
const LINE_WIDTH = 1.5 as LineWidth;

export type ZoneRect = { t1: number; t2: number; low: number; high: number };
export type Dot = { time: number; price: number };

export type LineDrawing = {
  type: "line";
  data: (LineData<UTCTimestamp> | WhitespaceData<UTCTimestamp>)[];
  options: { color: string; lineWidth: LineWidth; lineStyle: number; lineType: number };
};
export type ZoneDrawing = { type: "zone"; rects: ZoneRect[]; color: string; dashed: boolean };
export type DotsDrawing = { type: "dots"; dots: Dot[]; color: string; hollow?: boolean };
export type Drawing = LineDrawing | ZoneDrawing | DotsDrawing;

/** `element <(i % 5) + 1>`: declaration order, wrapping after 5 (AC-33, 6.13). */
export function elementColor(index: number, colors: ChartColors): string {
  return colors.elements[index % colors.elements.length] as string;
}

const ts = (seconds: number) => seconds as UTCTimestamp;

/** A value per chart bar; a removed value (`null`) is a whitespace point, which breaks the line
 * (AC-34). */
function lineData(c: Columns): LineDrawing["data"] {
  const value = c.value ?? [];
  return c.time.map((t, i) => {
    const v = value[i];
    return v === null || v === undefined ? { time: ts(t) } : { time: ts(t), value: v };
  });
}

/** Each zone value holds until the next value's time, the last one until `end`; a removed value
 * (null low or high) is a gap, and equal neighbours are one rectangle. */
function zoneRects(c: Columns, end: number): ZoneRect[] {
  const out: ZoneRect[] = [];
  const low = c.low ?? [];
  const high = c.high ?? [];
  c.time.forEach((t1, i) => {
    const lo = low[i];
    const hi = high[i];
    if (lo === null || lo === undefined || hi === null || hi === undefined) return;
    const t2 = Math.max(c.time[i + 1] ?? end, t1);
    const last = out[out.length - 1];
    if (last && last.t2 === t1 && last.low === lo && last.high === hi) last.t2 = t2;
    else out.push({ t1, t2, low: lo, high: hi });
  });
  return out;
}

type View = "used" | "final";
type Point = { time: number; value: number | null };

/** The values of `c` as points; a removed value is null. */
function points(c: Columns): Point[] {
  const value = c.value ?? [];
  return c.time.map((time, i) => ({ time, value: value[i] ?? null }));
}

/** The one row of `view` at an edge (AC-95), or null when there is none. */
function edgeColumns(edge: Element["before"], view: View): Columns | null {
  const c = edge?.[view];
  return c && c.time.length > 0 ? c : null;
}

function edgePoint(edge: Element["before"], view: View): Point | null {
  const c = edgeColumns(edge, view);
  return c ? (points(c)[0] ?? null) : null;
}

/** The value at `time` on the straight line from `p` to `q`; null when either is removed. */
function between(p: Point, q: Point, time: number): number | null {
  if (p.value === null || q.value === null) return null;
  return p.value + ((q.value - p.value) * (time - p.time)) / (q.time - p.time);
}

/** The points of one view of a `line` or `level` cut at the first and the last loaded bar
 * (AC-96, D-8): a `line` gets a point at `first` on its way from `before` to its first value in
 * range (or to `after` when it has none there), and one at `end` on its way from its last value
 * to `after`; a `level` holds `before` from `first` and its last value to `end`. A removed edge
 * value adds no point (6.26), nor does an edge where a value already sits (plan 1.3). */
function withEdges(e: Element, view: View, first: number, end: number): LineDrawing["data"] {
  const inside = points(e[view]);
  const before = edgePoint(e.before, view);
  const after = edgePoint(e.after, view);
  const head = inside[0] ?? null;
  const tail = inside[inside.length - 1] ?? before;
  const level = e.kind === "level";
  let start: number | null = null;
  if (before && first > before.time && (head === null || first < head.time)) {
    const to = head ?? after;
    start = level ? before.value : to ? between(before, to, first) : null;
  }
  let stop: number | null = null;
  if (tail && end > tail.time && !(start !== null && end === first)) {
    stop = level ? tail.value : after && end < after.time ? between(tail, after, end) : null;
  }
  const data = lineData(e[view]);
  if (start !== null) data.unshift({ time: ts(first), value: start });
  if (stop !== null) data.push({ time: ts(end), value: stop });
  return data;
}

/** A zone's values with its `before` value from `first` (AC-96), when no value is there. */
function zoneWithEdge(e: Element, view: View, first: number): Columns {
  const c = e[view];
  const before = edgeColumns(e.before, view);
  const head = c.time[0];
  const t = before?.time[0];
  if (!before || t === undefined || first <= t || (head !== undefined && first >= head)) return c;
  return {
    time: [first, ...c.time],
    low: [before.low?.[0] ?? null, ...(c.low ?? [])],
    high: [before.high?.[0] ?? null, ...(c.high ?? [])],
  };
}

function dots(c: Columns): Dot[] {
  const value = c.value ?? [];
  const out: Dot[] = [];
  c.time.forEach((time, i) => {
    const price = value[i];
    if (price !== null && price !== undefined) out.push({ time, price });
  });
  return out;
}

/** The tooltip of the chart bar opening at `time` (AC-90, AC-91): a line per ● or ring of a
 * `marker` element shown in the legend (not in `hidden`, ids `element:<name>`), in declaration
 * order, used before final (6.24). A used value reads `<name> · <value>`, a final one
 * `<name> (<final>) · <value>`, with `digits` decimals, then ` · <text>` when the text is not empty
 * (6.19). A removed final value draws nothing and has no line. */
export function tooltipLines(
  elements: readonly Element[],
  hidden: ReadonlySet<string>,
  time: number,
  digits: number,
  final: string,
): string[] {
  const out: string[] = [];
  for (const e of elements) {
    if (e.kind !== "marker" || hidden.has(`element:${e.name}`)) continue;
    for (const [c, label] of [
      [e.used, e.name],
      [e.final, `${e.name} (${final})`],
    ] as const) {
      const value = c.value ?? [];
      const text = c.text ?? [];
      c.time.forEach((t, i) => {
        const v = value[i];
        if (t !== time || v === null || v === undefined) return;
        const note = text[i];
        out.push(`${label} · ${v.toFixed(digits)}${note ? ` · ${note}` : ""}`);
      });
    }
  }
  return out;
}

/** What to draw for one element: its used values by kind (AC-33), and its final values dashed
 * 1 px in the same colour (AC-34). `first` and `end` are the first and the last loaded bar's
 * open times, where lines, levels and zones are cut with their edge values (AC-96). */
export function elementDrawings(
  e: Element,
  index: number,
  colors: ChartColors,
  first: number,
  end: number,
): Drawing[] {
  const color = elementColor(index, colors);
  const out: Drawing[] = [];
  if (e.kind === "line" || e.kind === "level") {
    const lineType = e.kind === "level" ? STEPS : 0;
    out.push({
      type: "line",
      data: withEdges(e, "used", first, end),
      options: { color, lineWidth: e.kind === "line" ? LINE_WIDTH : 1, lineStyle: 0, lineType },
    });
    if (e.has_final) {
      out.push({
        type: "line",
        data: withEdges(e, "final", first, end),
        options: { color, lineWidth: 1, lineStyle: DASHED, lineType },
      });
    }
  } else if (e.kind === "zone") {
    const used = zoneRects(zoneWithEdge(e, "used", first), end);
    out.push({ type: "zone", rects: used, color, dashed: false });
    if (e.has_final) {
      const final = zoneRects(zoneWithEdge(e, "final", first), end);
      out.push({ type: "zone", rects: final, color, dashed: true });
    }
  } else {
    out.push({ type: "dots", dots: dots(e.used), color });
    if (e.has_final) out.push({ type: "dots", dots: dots(e.final), color, hollow: true });
  }
  return out;
}
