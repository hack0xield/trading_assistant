import type { Chart, Trade } from "@/api/queries";
import { signedPoints, signedUsd } from "@/lib/format";
import { isoSeconds, localParts } from "@/lib/time";
import { type Element, tooltipLines } from "./elements";
import { snapped } from "./series";

export type BarTrades = { entries: number[]; exits: number[] };

export type TradeWords = { buy: string; short: string; pts: string; more: string };

export type BarWords = TradeWords & { final: string };

/** Trades listed in the tooltip at most; the rest are counted as `+<n> more` (B6-crowded-markers AC-6). */
const MAX_LINES = 10;

/** Per chart bar, the indexes of the trades entering and exiting on it, by the rule the markers
 * use (plan 1.10), so a line exists exactly where a marker is drawn. Built once per draw (7.2). */
export function tradesByBar(trades: Trade[], chart: Chart): Map<number, BarTrades> {
  const out = new Map<number, BarTrades>();
  const at = (bar: number) => {
    let got = out.get(bar);
    if (!got) {
      got = { entries: [], exits: [] };
      out.set(bar, got);
    }
    return got;
  };
  trades.forEach((t, i) => {
    const entry = snapped(chart, isoSeconds(t.entry_time));
    const exit = snapped(chart, isoSeconds(t.exit_time));
    if (entry !== null) at(entry).entries.push(i);
    if (exit !== null) at(exit).exits.push(i);
  });
  return out;
}

/** `−$46.00`, `+$1,046.00`, `$0.00`: the sign, then `$`, then the amount. */
function usd(v: number): string {
  const text = signedUsd(v);
  const sign = text.startsWith("+") || text.startsWith("−") ? text.slice(0, 1) : "";
  return `${sign}$${text.slice(sign.length)}`;
}

/** The indexes of the trades with a shown entry (side not hidden) or a shown exit (`exit` not
 * hidden) on the bar `time`, once each, by entry time then trade number (AC-5). Reads that bar's
 * entry of `byBar` only (B6-table-navigation 7.2). */
function shownTrades(
  trades: Trade[],
  byBar: Map<number, BarTrades>,
  hidden: ReadonlySet<string>,
  time: number,
): number[] {
  const here = byBar.get(time);
  if (!here) return [];
  const shown = new Set<number>();
  for (const i of here.entries) {
    const side = trades[i]?.direction === "long" ? "buy" : "short";
    if (!hidden.has(side)) shown.add(i);
  }
  if (!hidden.has("exit")) for (const i of here.exits) shown.add(i);
  const at = (i: number) => trades[i] as Trade;
  return [...shown].sort(
    (a, b) =>
      isoSeconds(at(a).entry_time) - isoSeconds(at(b).entry_time) || at(a).number - at(b).number,
  );
}

/** The index of the trade on the first line of the bar `time`'s tooltip, or null when the tooltip
 * lists no trade (B6-table-navigation AC-14, AC-21). */
export function firstTrade(
  trades: Trade[],
  byBar: Map<number, BarTrades>,
  hidden: ReadonlySet<string>,
  time: number,
): number | null {
  return shownTrades(trades, byBar, hidden, time)[0] ?? null;
}

/** One line per shown trade on the bar `time` (`shownTrades`): `Buy · 2021-03-04 12:34 → 13:05 ·
 * −46 pts · −$46.00`. The exit's date is left out on the entry's local date. More than 10
 * trades: the first 10, then `+<n> more` (AC-6); `words.more` carries `{n}`. */
export function tradeTooltipLines(
  trades: Trade[],
  byBar: Map<number, BarTrades>,
  hidden: ReadonlySet<string>,
  time: number,
  zone: string,
  words: TradeWords,
): string[] {
  const rows = shownTrades(trades, byBar, hidden, time).map((i) => trades[i] as Trade);
  const lines = rows.slice(0, MAX_LINES).map((t) => {
    const entry = localParts(isoSeconds(t.entry_time), zone);
    const exit = localParts(isoSeconds(t.exit_time), zone);
    const right = exit.date === entry.date ? exit.time : `${exit.date} ${exit.time}`;
    const side = t.direction === "long" ? words.buy : words.short;
    return `${side} · ${entry.date} ${entry.time} → ${right} · ${signedPoints(t.points)} ${words.pts} · ${usd(t.usd)}`;
  });
  if (rows.length > MAX_LINES) {
    lines.push(words.more.replace("{n}", String(rows.length - MAX_LINES)));
  }
  return lines;
}

/** The crosshair tooltip of the bar `time`: its trade lines, `+<n> more` included, then a line
 * per shown `marker` element (plan 1.6, AC-7). Empty means no tooltip (AC-8). */
export function barTooltipLines(
  trades: Trade[],
  byBar: Map<number, BarTrades>,
  elements: readonly Element[],
  hidden: ReadonlySet<string>,
  time: number,
  zone: string,
  digits: number,
  words: BarWords,
): string[] {
  return [
    ...tradeTooltipLines(trades, byBar, hidden, time, zone, words),
    ...tooltipLines(elements, hidden, time, digits, words.final),
  ];
}
