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
export type Dot = { time: number; price: number; text: string };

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

function dots(c: Columns): Dot[] {
  const value = c.value ?? [];
  const text = c.text ?? [];
  const out: Dot[] = [];
  c.time.forEach((time, i) => {
    const price = value[i];
    if (price !== null && price !== undefined) out.push({ time, price, text: text[i] ?? "" });
  });
  return out;
}

/** What to draw for one element: its used values by kind (AC-33), and its final values dashed
 * 1 px in the same colour (AC-34). `end` is the last loaded bar's open time. */
export function elementDrawings(
  e: Element,
  index: number,
  colors: ChartColors,
  end: number,
): Drawing[] {
  const color = elementColor(index, colors);
  const out: Drawing[] = [];
  if (e.kind === "line" || e.kind === "level") {
    const lineType = e.kind === "level" ? STEPS : 0;
    out.push({
      type: "line",
      data: lineData(e.used),
      options: { color, lineWidth: e.kind === "line" ? LINE_WIDTH : 1, lineStyle: 0, lineType },
    });
    if (e.has_final) {
      out.push({
        type: "line",
        data: lineData(e.final),
        options: { color, lineWidth: 1, lineStyle: DASHED, lineType },
      });
    }
  } else if (e.kind === "zone") {
    out.push({ type: "zone", rects: zoneRects(e.used, end), color, dashed: false });
    if (e.has_final) {
      out.push({ type: "zone", rects: zoneRects(e.final, end), color, dashed: true });
    }
  } else {
    out.push({ type: "dots", dots: dots(e.used), color });
    if (e.has_final) out.push({ type: "dots", dots: dots(e.final), color, hollow: true });
  }
  return out;
}
