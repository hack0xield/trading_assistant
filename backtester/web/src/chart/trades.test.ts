import { describe, expect, it } from "vitest";
import type { Chart, Trade } from "@/api/queries";
import { en, type Key, ru } from "@/lib/i18n";
import type { Element } from "./elements";
import { barTooltipLines, firstTrade, tradesByBar, tradeTooltipLines } from "./trades";

const T = 1740992400; // 2025-03-03 09:00 UTC
const H = 3600;
// Words from the app's dictionaries (AC-9); expected lines below are written by hand.
const words = (d: Record<Key, string>) => ({
  buy: d.tooltip_buy,
  short: d.tooltip_short,
  pts: d.pts_word,
  more: d.tooltip_more,
});
const EN = words(en);
const RU = words(ru);
const NONE: ReadonlySet<string> = new Set();

const CHART: Chart = {
  timeframe: "H1",
  from: T,
  to: T + 4 * H,
  bars: {
    time: [T, T + H, T + 2 * H, T + 3 * H],
    open: [1, 1, 1, 1],
    high: [2, 2, 2, 2],
    low: [0.5, 0.5, 0.5, 0.5],
    close: [1, 1, 1, 1],
  },
  elements: [],
};

function trade(over: Partial<Trade>): Trade {
  return {
    direction: "long",
    entry_time: "2025-03-03T10:00:00Z",
    entry_price: 1.2,
    exit_time: "2025-03-03T11:00:00Z",
    exit_price: 1.3,
    volume: 1,
    points: -46,
    usd: -46,
    exit_reason: "signal",
    initial_sl: null,
    initial_tp: null,
    number: 1,
    ambiguous: false,
    position_id: null,
    tag: null,
    r: null,
    ...over,
  };
}

const lines = (trades: Trade[], hidden: ReadonlySet<string> = NONE, time = T + H, words = EN) =>
  tradeTooltipLines(trades, tradesByBar(trades, CHART), hidden, time, "UTC", words);

describe("tradesByBar", () => {
  it("indexes entries and exits by their chart bar, nothing at or after the end (1.10)", () => {
    const trades = [
      trade({}),
      trade({ entry_time: "2025-03-03T12:00:00Z", exit_time: "2025-03-03T13:00:00Z" }),
    ];
    const got = tradesByBar(trades, CHART);
    expect(got.get(T + H)).toEqual({ entries: [0], exits: [] });
    expect(got.get(T + 2 * H)).toEqual({ entries: [], exits: [0] });
    expect(got.get(T + 3 * H)).toEqual({ entries: [1], exits: [] });
  });
});

describe("tradeTooltipLines", () => {
  it("AC-5: the spec's example line, exit date left out on the entry's date", () => {
    const t = trade({
      entry_time: "2025-03-03T10:34:00Z",
      exit_time: "2025-03-03T11:05:00Z",
    });
    expect(lines([t])).toEqual(["Buy · 2025-03-03 10:34 → 11:05 · −46 pts · −$46.00"]);
  });

  it("a trade crossing midnight shows the exit's date", () => {
    const t = trade({
      direction: "short",
      entry_time: "2025-03-03T23:30:00Z",
      exit_time: "2025-03-04T00:15:00Z",
      points: 1234,
      usd: 1046,
    });
    const c: Chart = {
      ...CHART,
      bars: { ...CHART.bars, time: [T + 14 * H, T + 15 * H, T + 16 * H, T + 17 * H] },
      from: T + 14 * H,
      to: T + 18 * H,
    };
    const got = tradeTooltipLines([t], tradesByBar([t], c), NONE, T + 14 * H, "UTC", EN);
    expect(got).toEqual(["Short · 2025-03-03 23:30 → 2025-03-04 00:15 · +1,234 pts · +$1,046.00"]);
  });

  it("6.1: a reversal lists both trades on the shared bar, by entry time", () => {
    const a = trade({ number: 1 });
    const b = trade({
      number: 2,
      direction: "short",
      entry_time: "2025-03-03T11:00:00Z",
      exit_time: "2025-03-03T12:00:00Z",
    });
    expect(lines([b, a], NONE, T + 2 * H)).toEqual([
      "Buy · 2025-03-03 10:00 → 11:00 · −46 pts · −$46.00",
      "Short · 2025-03-03 11:00 → 12:00 · −46 pts · −$46.00",
    ]);
  });

  it("6.2: a zero-length trade is one line", () => {
    const t = trade({ exit_time: "2025-03-03T10:00:00Z", points: 0, usd: 0 });
    expect(lines([t])).toEqual(["Buy · 2025-03-03 10:00 → 10:00 · 0 pts · $0.00"]);
  });

  it("6.3: a trade over two bars has a line on each", () => {
    const t = trade({});
    expect(lines([t], NONE, T + H)).toHaveLength(1);
    expect(lines([t], NONE, T + 2 * H)).toHaveLength(1);
    expect(lines([t], NONE, T)).toEqual([]);
  });

  it("same entry time: ordered by trade number", () => {
    const a = trade({ number: 7, points: 1, usd: 1 });
    const b = trade({ number: 3, points: 2, usd: 2 });
    expect(lines([a, b]).map((l) => l.split(" · ")[2])).toEqual(["+2 pts", "+1 pts"]);
  });

  it("6.6: hidden Buy entries drop the entry's line but the exit's bar still lists it", () => {
    const t = trade({});
    const hidden = new Set(["buy"]);
    expect(lines([t], hidden, T + H)).toEqual([]);
    expect(lines([t], hidden, T + 2 * H)).toHaveLength(1);
    expect(lines([t], new Set(["exit"]), T + 2 * H)).toEqual([]);
    expect(lines([t], new Set(["exit"]), T + H)).toHaveLength(1);
  });

  it("a hidden side leaves the other side's lines", () => {
    const a = trade({ number: 1 });
    const b = trade({ number: 2, direction: "short" });
    expect(lines([a, b], new Set(["short"]), T + H)).toHaveLength(1);
    expect(lines([a, b], new Set(["short", "buy"]), T + H)).toEqual([]);
  });

  it("AC-6: 10 trades list in full, 11 give 10 lines and `+1 more`", () => {
    const ten = Array.from({ length: 10 }, (_, i) => trade({ number: i + 1 }));
    expect(lines(ten)).toHaveLength(10);
    const eleven = [...ten, trade({ number: 11 })];
    const got = lines(eleven);
    expect(got).toHaveLength(11);
    expect(got.at(-1)).toBe("+1 more");
    const twelve = [...eleven, trade({ number: 12 })];
    expect(lines(twelve).at(-1)).toBe("+2 more");
  });

  it("AC-8, 6.8: an empty bar and a run with no trades give no lines", () => {
    expect(lines([trade({})], NONE, T + 3 * H)).toEqual([]);
    expect(lines([])).toEqual([]);
  });

  it("AC-5: the exit's date is left out by the local date, not the UTC date", () => {
    // Kiritimati is UTC+14: 09:30–10:15 UTC is one UTC date but crosses local midnight.
    const t = trade({ entry_time: "2025-03-03T09:30:00Z", exit_time: "2025-03-03T10:15:00Z" });
    const at = (zone: string) => tradeTooltipLines([t], tradesByBar([t], CHART), NONE, T, zone, EN);
    expect(at("Pacific/Kiritimati")).toEqual([
      "Buy · 2025-03-03 23:30 → 2025-03-04 00:15 · −46 pts · −$46.00",
    ]);
    expect(at("UTC")).toEqual(["Buy · 2025-03-03 09:30 → 10:15 · −46 pts · −$46.00"]);
  });

  it("AC-9: Russian words, the same numbers and times", () => {
    const t = trade({});
    const enLines = lines([t]);
    const ruLines = lines([t], NONE, T + H, RU);
    expect(ruLines).toEqual(["Покупка · 2025-03-03 10:00 → 11:00 · −46 пт · −$46.00"]);
    expect(enLines[0]?.replace("Buy", "Покупка").replace("pts", "пт")).toBe(ruLines[0]);
    const many = Array.from({ length: 12 }, (_, i) => trade({ number: i + 1 }));
    expect(lines(many, NONE, T + H, RU).at(-1)).toBe("+2 ещё");
  });
});

describe("barTooltipLines", () => {
  const WORDS = { ...EN, final: "final" };
  const peak: Element = {
    name: "Peak",
    kind: "marker",
    has_final: true,
    used: { time: [T + H], value: [1.2], text: ["peak 5"] },
    final: { time: [T + H], value: [1.25], text: [null] },
  };
  const bar = (trades: Trade[], hidden: ReadonlySet<string> = NONE) =>
    barTooltipLines(trades, tradesByBar(trades, CHART), [peak], hidden, T + H, "UTC", 2, WORDS);

  it("AC-7: trade lines come first, then the element lines", () => {
    expect(bar([trade({})])).toEqual([
      "Buy · 2025-03-03 10:00 → 11:00 · −46 pts · −$46.00",
      "Peak · 1.20 · peak 5",
      "Peak (final) · 1.25",
    ]);
  });

  it("1.6: more than 10 trades put `+<n> more` before the element lines, which don't count", () => {
    const many = Array.from({ length: 12 }, (_, i) => trade({ number: i + 1 }));
    const got = bar(many);
    expect(got).toHaveLength(13);
    expect(got.slice(0, 10).every((l) => l.startsWith("Buy · "))).toBe(true);
    expect(got.slice(10)).toEqual(["+2 more", "Peak · 1.20 · peak 5", "Peak (final) · 1.25"]);
  });

  it("AC-7: hidden trades leave the element lines; a hidden element leaves the trade lines", () => {
    expect(bar([trade({})], new Set(["buy"]))).toEqual([
      "Peak · 1.20 · peak 5",
      "Peak (final) · 1.25",
    ]);
    expect(bar([trade({})], new Set(["element:Peak"]))).toEqual([
      "Buy · 2025-03-03 10:00 → 11:00 · −46 pts · −$46.00",
    ]);
  });
});

describe("firstTrade", () => {
  const first = (trades: Trade[], time: number, hidden: ReadonlySet<string> = NONE) =>
    firstTrade(trades, tradesByBar(trades, CHART), hidden, time);

  it("6.3: a crowded bar gives the earliest entry, then the lowest number", () => {
    const late = trade({ number: 1, entry_time: "2025-03-03T10:40:00Z" });
    const b = trade({ number: 5, entry_time: "2025-03-03T10:10:00Z" });
    const a = trade({ number: 4, entry_time: "2025-03-03T10:10:00Z" });
    // Indexes: late 0, b 1, a 2; the tooltip's first line is #4 (index 2).
    expect(first([late, b, a], T + H)).toBe(2);
  });

  it("6.4: an exit-only bar gives the trade exiting there; a bar with neither gives null", () => {
    const t = trade({});
    expect(first([t], T + 2 * H)).toBe(0);
    expect(first([t], T + 3 * H)).toBeNull();
    expect(first([], T + H)).toBeNull();
  });

  it("AC-21: a hidden side is skipped, and only hidden markers give null", () => {
    const buy = trade({ number: 1, entry_time: "2025-03-03T10:00:00Z" });
    const short = trade({ number: 2, direction: "short", entry_time: "2025-03-03T10:30:00Z" });
    expect(first([buy, short], T + H, new Set(["buy"]))).toBe(1);
    expect(first([buy, short], T + H, new Set(["buy", "short"]))).toBeNull();
    // On the exit bar, hiding `exit` leaves nothing; hiding the side leaves the exit.
    expect(first([buy], T + 2 * H, new Set(["exit"]))).toBeNull();
    expect(first([buy], T + 2 * H, new Set(["buy"]))).toBe(0);
  });
});
