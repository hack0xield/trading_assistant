import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Chart, Trade } from "@/api/queries";
import { lw } from "./chartRecorder";
import {
  CHART,
  chartQueries,
  DAY,
  dragPrice,
  END,
  echo,
  emit,
  held,
  LONG_THEN_SHORT,
  ORDERS,
  open,
  pages,
  quiet,
  registerRunViewerHooks,
  replies,
  START,
  T0,
} from "./runViewerHarness";

vi.mock("lightweight-charts", () => import("./chartRecorder").then((m) => m.chartLibrary()));
registerRunViewerHooks();

describe("run viewer chart to row (B6-table-navigation)", () => {
  // 60 zero-length trades, trade n on bar n − 1 of a 61-bar H1 chart from T0; bar 60 is empty.
  const iso = (sec: number) => new Date(sec * 1000).toISOString().replace(".000Z", "Z");
  const barOf = (n: number) => T0 + (n - 1) * 3600;
  const SIXTY: Trade[] = Array.from({ length: 60 }, (_, i) => ({
    ...(LONG_THEN_SHORT[0] as Trade),
    number: i + 1,
    entry_time: iso(barOf(i + 1)),
    exit_time: iso(barOf(i + 1)),
  }));
  const times = Array.from({ length: 61 }, (_, i) => T0 + i * 3600);
  const WIDE: Chart = {
    ...CHART,
    from: T0,
    to: T0 + 61 * 3600,
    bars: {
      time: times,
      open: times.map(() => 1.04),
      high: times.map(() => 1.042),
      low: times.map(() => 1.039),
      close: times.map(() => 1.041),
    },
  };
  let scroll: ReturnType<typeof vi.fn>;
  beforeEach(() => {
    scroll = vi.fn();
    Element.prototype.scrollIntoView = scroll as never;
    replies.trades = [{ status: 200, body: { trades: SIXTY } }];
    replies.chart = [{ status: 200, body: WIDE }];
  });
  afterEach(() => {
    delete (Element.prototype as { scrollIntoView?: unknown }).scrollIntoView;
  });
  const narrowScreen = () =>
    vi.stubGlobal("matchMedia", () => ({
      matches: true,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
    }));
  const clickBar = (time: number) =>
    act(async () => lw.onClick?.({ time, point: { x: 10, y: 10 } }));
  const tradePages = () => pages.filter((u) => u.pathname.endsWith("/trades"));
  const lastPage = () => {
    const u = tradePages().at(-1);
    return `${u?.searchParams.get("sort")} ${u?.searchParams.get("offset")}`;
  };
  // The # of each highlighted trade row: the first cell on wide screens, `#<n>` on phones.
  const highlighted = () => [
    ...screen
      .queryAllByRole("row")
      .filter((r) => r.getAttribute("aria-current") === "true")
      .map((r) => r.querySelector("td")?.textContent),
    ...screen
      .queryAllByRole("button", { pressed: true })
      .map((b) => /^#(\d+)/.exec(b.textContent ?? "")?.[1])
      .filter((n) => n !== undefined),
  ];
  const tabOpen = (name: RegExp) => screen.getByRole("tab", { name }).getAttribute("aria-selected");
  // Scrolls of anything but the tabs, which a tab click brings into view (B2-run-panels AC-16).
  const otherScrolls = () =>
    scroll.mock.contexts.filter((el) => (el as Element).id !== "run-tabs") as Element[];
  const opened = async () => {
    open();
    const el = await screen.findByTestId("run-chart");
    await waitFor(() => expect(el.dataset.bars).toBe("61"));
    await waitFor(() => expect(tradePages().length).toBeGreaterThan(0));
    await screen.findAllByText(/Long/);
  };

  it("AC-14, AC-15, 6.6: a bar click on trade 55 of 60 opens Trades at offset 50 with #55 highlighted and moves nothing", async () => {
    await opened();
    await userEvent.click(screen.getByRole("tab", { name: /^Log/ }));
    const before = chartQueries.length;
    lw.visible.mockClear();
    scroll.mockClear();
    await clickBar(barOf(55));
    await waitFor(() => expect(highlighted()).toEqual(["55"]));
    expect(tabOpen(/^Trades/)).toBe("true");
    expect(lastPage()).toBe("asc 50");
    expect(screen.getAllByTestId("pager-top")[0]).toHaveTextContent("51–60 of 60");
    // AC-18: the row is scrolled just into view, once.
    expect(otherScrolls()).toHaveLength(1);
    expect(otherScrolls()[0]?.tagName).toBe("TR");
    expect(scroll).toHaveBeenLastCalledWith({ block: "nearest" });
    await new Promise((r) => setTimeout(r, 300));
    expect(chartQueries).toHaveLength(before);
    expect(lw.visible).not.toHaveBeenCalled();
    expect(lw.autoScale).toBe(true);
  });

  it("AC-14, D-2, AC-23: newest first on page 2, a click on trade 55 asks offset 0", async () => {
    await opened();
    await userEvent.click(screen.getByRole("button", { name: "# ↑" }));
    await waitFor(() => expect(lastPage()).toBe("desc 0"));
    const next = screen.getAllByRole("button", { name: "Next page" })[0] as HTMLElement;
    await userEvent.click(next);
    await waitFor(() => expect(lastPage()).toBe("desc 50"));
    const asked = tradePages().length;
    await clickBar(barOf(55));
    await waitFor(() => expect(highlighted()).toEqual(["55"]));
    // Offset 0 newest first is held from the preload (B6-one-paint AC-16): no page is asked.
    expect(screen.getAllByTestId("pager-top")[0]).toHaveTextContent("1–50 of 60");
    expect(tradePages()).toHaveLength(asked);
  });

  it("AC-16, AC-24: › after the click goes to trade 56 and highlights it", async () => {
    await opened();
    await clickBar(barOf(55));
    await waitFor(() => expect(highlighted()).toEqual(["55"]));
    expect(screen.getByTestId("chart-trade")).toHaveTextContent("#55 of 60");
    lw.visible.mockClear();
    await userEvent.click(screen.getByRole("button", { name: "Next trade" }));
    expect(screen.getByTestId("chart-trade")).toHaveTextContent("#56 of 60");
    await waitFor(() => expect(highlighted()).toEqual(["56"]));
    await waitFor(() => expect(lw.visible).toHaveBeenCalled());
  });

  it("AC-17, AC-20: on a phone the header shows #55 of 60 and nothing scrolls", async () => {
    narrowScreen();
    await opened();
    scroll.mockClear();
    await clickBar(barOf(55));
    await waitFor(() => expect(highlighted()).toEqual(["55"]));
    expect(screen.getByTestId("chart-trade")).toHaveTextContent("#55 of 60");
    expect(lastPage()).toBe("asc 50");
    expect(scroll).not.toHaveBeenCalled();
  });

  it("AC-21: a bar with no trade, or only hidden markers, changes nothing", async () => {
    await opened();
    await userEvent.click(screen.getByRole("tab", { name: /^Log/ }));
    const asked = tradePages().length;
    lw.visible.mockClear();
    scroll.mockClear();
    await clickBar(T0 + 60 * 3600);
    await userEvent.click(screen.getByRole("checkbox", { name: "Buy entries" }));
    await userEvent.click(screen.getByRole("checkbox", { name: "Exits" }));
    await clickBar(barOf(55));
    await new Promise((r) => setTimeout(r, 300));
    expect(tabOpen(/^Log/)).toBe("true");
    expect(tradePages()).toHaveLength(asked);
    expect(screen.queryByTestId("chart-trade")).toBeNull();
    expect(lw.visible).not.toHaveBeenCalled();
    expect(otherScrolls()).toEqual([]);
    await userEvent.click(screen.getByRole("tab", { name: /^Trades/ }));
    expect(highlighted()).toEqual([]);
  });

  it("6.3: a crowded bar picks the earliest entry, then the lowest number", async () => {
    const at = (n: number, minute: string): Trade => ({
      ...(LONG_THEN_SHORT[0] as Trade),
      number: n,
      entry_time: `2025-03-03T01:${minute}:00Z`,
      exit_time: `2025-03-03T01:${minute}:00Z`,
    });
    replies.trades = [{ status: 200, body: { trades: [at(1, "40"), at(2, "10"), at(3, "10")] } }];
    await opened();
    await clickBar(T0 + 3600);
    await waitFor(() => expect(highlighted()).toEqual(["2"]));
  });

  it("AC-24, AC-25, AC-26, 6.15: › from a highlighted order row highlights the trade, turns Trades to its page and keeps Orders open, with no scroll", async () => {
    replies.orders = [
      {
        status: 200,
        body: {
          orders: {
            ...ORDERS,
            order_id: [7],
            time: [barOf(54) + 1800],
            event: ["placed"],
            type: ["limit"],
            side: ["buy"],
            volume: [1],
            price: [1.04],
            sl: [null],
            tp: [null],
            expires: [null],
            oco: [null],
            fill_price: [null],
            reason: [null],
          },
        },
      },
    ];
    // Later loads answer the range asked with the same bars, so the order's jump is placed.
    replies.chart = [
      { status: 200, body: WIDE },
      {
        status: 200,
        body: (q: URLSearchParams) => ({
          ...WIDE,
          from: Number(q.get("from")),
          to: Number(q.get("to")),
        }),
      },
    ];
    await opened();
    await userEvent.click(screen.getByRole("tab", { name: /^Orders/ }));
    const panel = await screen.findByRole("tabpanel");
    await waitFor(() => expect(within(panel).getAllByRole("row").length).toBeGreaterThan(1));
    lw.visible.mockClear();
    await userEvent.click(within(panel).getAllByRole("row")[1] as HTMLElement);
    expect(within(panel).getAllByRole("row")[1]).toHaveAttribute("aria-current", "true");
    // Its jump is placed at once (no load); › then counts from the order's time, T0 + 53:30, to trade 55.
    await waitFor(() => expect(lw.visible).toHaveBeenCalled());
    await waitFor(() => expect(screen.getByRole("button", { name: "Next trade" })).toBeEnabled());
    scroll.mockClear();
    await userEvent.click(screen.getByRole("button", { name: "Next trade" }));
    expect(screen.getByTestId("chart-trade")).toHaveTextContent("#55 of 60");
    await waitFor(() => expect(lastPage()).toBe("asc 50"));
    expect(tabOpen(/^Orders/)).toBe("true");
    expect(highlighted()).toEqual([]);
    expect(scroll).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole("tab", { name: /^Trades/ }));
    await waitFor(() => expect(highlighted()).toEqual(["55"]));
    expect(otherScrolls()).toEqual([]);
  });

  it("6.13: newest first on page 2, a click on trade 10, then › turns to page 1 for trade 11", async () => {
    await opened();
    await userEvent.click(screen.getByRole("button", { name: "# ↑" }));
    await waitFor(() => expect(lastPage()).toBe("desc 0"));
    // The flip itself turned no page and kept no highlight to move (AC-12).
    await clickBar(barOf(10));
    await waitFor(() => expect(lastPage()).toBe("desc 50"));
    await waitFor(() => expect(highlighted()).toEqual(["10"]));
    const asked = tradePages().length;
    await userEvent.click(screen.getByRole("button", { name: "Next trade" }));
    await waitFor(() => expect(highlighted()).toEqual(["11"]));
    // Offset 0 newest first is held from the preload (B6-one-paint AC-16): no page is asked.
    expect(screen.getAllByTestId("pager-top")[0]).toHaveTextContent("1–50 of 60");
    expect(tradePages()).toHaveLength(asked);
  });

  it("6.7, 6.14: a failed page shows its strip, and Retry shows the row highlighted and scrolled", async () => {
    // The second answer goes to the preload of newest first (B6-one-paint AC-16).
    replies.tradesPage = [{ status: 200 }, { status: 200 }, { status: 500 }, { status: 200 }];
    await opened();
    scroll.mockClear();
    await clickBar(barOf(55));
    const panel = await screen.findByRole("tabpanel");
    const strip = await within(panel).findByRole("alert");
    expect(strip).toHaveTextContent("Could not load trades: 500");
    expect(otherScrolls()).toEqual([]);
    await userEvent.click(within(strip).getByRole("button", { name: "Retry" }));
    await waitFor(() => expect(highlighted()).toEqual(["55"]));
    expect(lastPage()).toBe("asc 50");
    await waitFor(() => expect(otherScrolls()).toHaveLength(1));
  });

  // A jump's load held until `release()`, answering the range asked with the same 61 bars, so
  // the jump it waits for would be placed (B6-chart-jumps AC-9); later loads answer the same way.
  const COVER = {
    status: 200,
    body: (q: URLSearchParams) => ({
      ...WIDE,
      from: Number(q.get("from")),
      to: Number(q.get("to")),
    }),
  };
  const holdJumpLoad = () => {
    const load = held(COVER);
    replies.chart = [{ status: 200, body: WIDE }, load.reply, COVER];
    return load;
  };
  // ‹ from the whole run's centre goes to trade 60, at T0 + 59 h: its padded range reaches past
  // the 61 loaded bars, so the jump waits for a load (B6-chart-jumps AC-7).
  const stepBackWaiting = async () => {
    const asked = chartQueries.length;
    const previous = screen.getByRole("button", { name: "Previous trade" });
    await waitFor(() => expect(previous).toBeEnabled());
    await userEvent.click(previous);
    await waitFor(() => expect(chartQueries).toHaveLength(asked + 1));
    await waitFor(() => expect(highlighted()).toEqual(["60"]));
  };
  // Releases the held load and waits until the run viewer is quiet: a dropped jump's answer is
  // never drawn, as the bars kept are held (B6-one-paint AC-13, Constraint 1.3).
  const answer = async (load: { release: () => void }) => {
    load.release();
    await quiet();
  };
  const views = () => lw.visible.mock.calls.map(([v]) => v as { from: number; to: number });
  // The whole run's view the run opened with, which the bar click keeps (AC-15).
  const KEPT = { from: START, to: END };

  it("AC-27, 6.17: a bar click on trade 30 while a ‹ jump waits drops it: its load keeps the view and price scale, #30 stays, › goes to 31", async () => {
    narrowScreen();
    const load = holdJumpLoad();
    await opened();
    dragPrice(1.04, 1.042);
    await stepBackWaiting();
    lw.visible.mockClear();
    await clickBar(barOf(30));
    await waitFor(() => expect(highlighted()).toEqual(["30"]));
    await answer(load);
    expect(views().every((v) => v.from === KEPT.from && v.to === KEPT.to)).toBe(true);
    expect(lw.autoScale).toBe(false);
    expect(highlighted()).toEqual(["30"]);
    expect(screen.getByTestId("chart-trade")).toHaveTextContent("#30 of 60");
    await userEvent.click(screen.getByRole("button", { name: "Next trade" }));
    expect(screen.getByTestId("chart-trade")).toHaveTextContent("#31 of 60");
    await waitFor(() => expect(highlighted()).toEqual(["31"]));
  });

  it("AC-27: a bar click on trade 30 while a trade row's jump waits drops it the same way", async () => {
    const load = holdJumpLoad();
    await opened();
    dragPrice(1.04, 1.042);
    const asked = chartQueries.length;
    // Trade 5, at T0 + 4 h: its padded range starts before the first loaded bar.
    const row = screen.getAllByRole("row").find((r) => r.querySelector("td")?.textContent === "5");
    await userEvent.click(row as HTMLElement);
    await waitFor(() => expect(chartQueries).toHaveLength(asked + 1));
    await waitFor(() => expect(highlighted()).toEqual(["5"]));
    lw.visible.mockClear();
    await clickBar(barOf(30));
    await waitFor(() => expect(highlighted()).toEqual(["30"]));
    await answer(load);
    expect(views().every((v) => v.from === KEPT.from && v.to === KEPT.to)).toBe(true);
    expect(lw.autoScale).toBe(false);
    expect(highlighted()).toEqual(["30"]);
    expect(screen.getByTestId("chart-trade")).toHaveTextContent("#30 of 60");
    await userEvent.click(screen.getByRole("button", { name: "Next trade" }));
    expect(screen.getByTestId("chart-trade")).toHaveTextContent("#31 of 60");
    await waitFor(() => expect(highlighted()).toEqual(["31"]));
  });

  it("AC-28, 6.19: a click on a bar with no trade while a ‹ jump waits keeps it: its load moves the view to trade 60 once, auto-scale on", async () => {
    const load = holdJumpLoad();
    await opened();
    dragPrice(1.04, 1.042);
    await stepBackWaiting();
    lw.visible.mockClear();
    await clickBar(T0 + 60 * 3600);
    await answer(load);
    // Trade 60 at T0 + 59 h with 10 H1 bars either side (B6-chart-jumps AC-1, AC-4).
    const view = { from: T0 + 49 * 3600, to: T0 + 69 * 3600 };
    expect(views().length).toBeGreaterThan(0);
    expect(views().every((v) => v.from === view.from && v.to === view.to)).toBe(true);
    expect(lw.autoScale).toBe(true);
    expect(highlighted()).toEqual(["60"]);
    expect(screen.getByTestId("chart-trade")).toHaveTextContent("#60 of 60");
  });

  // Answers only the range asked, as the server does: on the T0 grid inside the run's period, D1
  // bars for a range over 30 days and H1 bars otherwise (B2-run-viewer AC-9). The whole run opens
  // on D1 bars, too coarse for a jump's padding, so a jump waits for its load (B6-chart-jumps AC-7).
  const ranged = {
    status: 200,
    body: (q: URLSearchParams): Chart => {
      const from = Number(q.get("from"));
      const to = Number(q.get("to"));
      const step = to - from > 30 * DAY ? DAY : 3600;
      const first = Math.max(from, START);
      const time: number[] = [];
      for (let t = T0 + Math.ceil((first - T0) / step) * step; t < Math.min(to, END); t += step)
        time.push(t);
      const timeframe = step === DAY ? "D1" : "H1";
      const price = step === DAY ? 1.06 : 1.042;
      return {
        ...CHART,
        timeframe,
        from,
        to,
        bars: {
          time,
          open: time.map(() => 1.04),
          high: time.map(() => price),
          low: time.map(() => 1.039),
          close: time.map(() => 1.041),
        },
      };
    },
  };
  const openRanged = async () => {
    open();
    const el = await screen.findByTestId("run-chart");
    await waitFor(() => expect(el.dataset.timeframe).toBe("D1"));
    await waitFor(() => expect(tradePages().length).toBeGreaterThan(0));
    await screen.findAllByText(/Long/);
    return el;
  };
  const tradeRow = (n: number) =>
    screen.getAllByRole("row").find((r) => r.querySelector("td")?.textContent === String(n));

  it("AC-27, AC-15, 6.17: after a bar click drops a waiting jump, its load leaves the whole run's D1 bars drawn, auto-scale on, with no load", async () => {
    const load = held(ranged);
    replies.chart = [ranged, load.reply, ranged];
    const el = await openRanged();
    const drawn = [...lw.times];
    await stepBackWaiting();
    const asked = chartQueries.length;
    lw.visible.mockClear();
    // D1 bar T0 + 1 day holds trades 25–48; the earliest entry is trade 25.
    await clickBar(T0 + DAY);
    await waitFor(() => expect(highlighted()).toEqual(["25"]));
    load.release();
    await new Promise((r) => setTimeout(r, 300));
    // The jump's H1 bars around trade 60 would leave most of the kept view empty (B2-run-viewer
    // AC-28) and auto-scale would fit them.
    expect(lw.times).toEqual(drawn);
    expect(el.dataset.timeframe).toBe("D1");
    expect(views().every((v) => v.from === KEPT.from && v.to === KEPT.to)).toBe(true);
    expect(lw.autoScale).toBe(true);
    expect(chartQueries).toHaveLength(asked);
    expect(screen.getByTestId("chart-trade")).toHaveTextContent("#25 of 60");
  });

  it("AC-27, AC-15, 6.18: a bar click after the waiting jump's load failed drops it: the strip and Retry go, nothing moves or loads, and no jump lands", async () => {
    // A refetch of the jump's range would get bars that place it (B6-chart-jumps AC-12).
    replies.chart = [ranged, { status: 500 }, ranged];
    const el = await openRanged();
    const drawn = [...lw.times];
    dragPrice(1.04, 1.06);
    await stepBackWaiting();
    expect(await screen.findByText("Could not load chart: 500")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Retry" })).toBeInTheDocument();
    const asked = chartQueries.length;
    lw.visible.mockClear();
    await clickBar(T0 + DAY);
    await waitFor(() => expect(highlighted()).toEqual(["25"]));
    await waitFor(() => expect(screen.queryByText(/Could not load chart/)).toBeNull());
    expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
    // Focus and reconnect are what would refetch a query on its own.
    act(() => {
      document.dispatchEvent(new Event("visibilitychange"));
      window.dispatchEvent(new Event("focus"));
      window.dispatchEvent(new Event("online"));
    });
    await new Promise((r) => setTimeout(r, 300));
    expect(views()).toEqual([]);
    expect(chartQueries).toHaveLength(asked);
    expect(lw.times).toEqual(drawn);
    expect(el.dataset.timeframe).toBe("D1");
    expect(lw.autoScale).toBe(false);
    expect(highlighted()).toEqual(["25"]);
    expect(screen.getByTestId("chart-trade")).toHaveTextContent("#25 of 60");
  });

  it("AC-27, B2-run-viewer AC-28: after a pan out of the loaded range and ‹ within 200 ms, a bar click loads the panned view as a pan does, keeps it, and the jump never lands", async () => {
    const load = held(ranged);
    replies.chart = [ranged, load.reply, ranged];
    await openRanged();
    // The whole run asked its period with one width either side, so it ends at END + (END −
    // START); a 100-day view from 170 days after T0 ends past it, but its load reaches the bars.
    const panned = { from: T0 + 170 * DAY, to: T0 + 270 * DAY };
    expect(panned.to).toBeGreaterThan(END + (END - START));
    const first = lw.times[0] as number;
    const asked = chartQueries.length;
    await emit((panned.from - first) / DAY, (panned.to - first) / DAY);
    await stepBackWaiting();
    // ‹ came before the pan's debounced load, so only the jump's load was asked.
    expect(chartQueries).toHaveLength(asked + 1);
    lw.visible.mockClear();
    await clickBar(T0 + DAY);
    await waitFor(() => expect(highlighted()).toEqual(["25"]));
    await waitFor(() => expect(chartQueries).toHaveLength(asked + 2));
    const width = panned.to - panned.from;
    expect(Number(chartQueries.at(-1)?.get("from"))).toBe(panned.from - width);
    expect(Number(chartQueries.at(-1)?.get("to"))).toBe(panned.to + width);
    await waitFor(() => expect(views().at(-1)).toEqual(panned));
    load.release();
    await new Promise((r) => setTimeout(r, 300));
    expect(views().every((v) => v.from === panned.from && v.to === panned.to)).toBe(true);
    expect(highlighted()).toEqual(["25"]);
    expect(screen.getByTestId("chart-trade")).toHaveTextContent("#25 of 60");
  });

  it("B6-chart-jumps AC-13: a bar click on the trade a row jump placed keeps it placed, so the row again neither moves the view nor loads", async () => {
    replies.chart = [ranged];
    const el = await openRanged();
    await userEvent.click(tradeRow(30) as HTMLElement);
    await waitFor(() => expect(el.dataset.timeframe).toBe("H1"));
    // The jump's own load, and none after its placed view (B6-one-paint AC-3).
    await quiet();
    expect(chartQueries).toHaveLength(2);
    dragPrice(1.04, 1.042);
    await clickBar(barOf(30));
    await waitFor(() => expect(highlighted()).toEqual(["30"]));
    const asked = chartQueries.length;
    lw.visible.mockClear();
    await userEvent.click(tradeRow(30) as HTMLElement);
    await new Promise((r) => setTimeout(r, 300));
    expect(lw.visible).not.toHaveBeenCalled();
    expect(lw.autoScale).toBe(false);
    expect(chartQueries).toHaveLength(asked);
  });
});

describe("run viewer ‹ › highlight (B6-table-navigation)", () => {
  it("AC-24: a dropped jump keeps the highlight on the trade › went to", async () => {
    const trade = (n: number, h: number): Trade => ({
      ...(LONG_THEN_SHORT[0] as Trade),
      number: n,
      entry_time: `2025-06-10T${h}:00:00Z`,
      exit_time: `2025-06-10T${h + 1}:00:00Z`,
    });
    replies.trades = [{ status: 200, body: { trades: [trade(1, 10), trade(2, 12)] } }];
    const jump = held(echo("M30"));
    replies.chart = [{ status: 200, body: CHART }, jump.reply, "pending"];
    open();
    const el = await screen.findByTestId("run-chart");
    await waitFor(() => expect(el.dataset.bars).toBe("2"));
    const next = screen.getByRole("button", { name: "Next trade" });
    await waitFor(() => expect(next).toBeEnabled());
    await userEvent.click(next);
    await waitFor(() => expect(chartQueries).toHaveLength(2));
    const current = () =>
      screen.getAllByRole("row").filter((r) => r.getAttribute("aria-current") === "true");
    await waitFor(() =>
      expect(current().map((r) => r.querySelector("td")?.textContent)).toEqual(["1"]),
    );
    await userEvent.click(screen.getByRole("button", { name: "Whole run" }));
    jump.release();
    // The dropped jump's answer is never drawn (B6-one-paint AC-13).
    await quiet();
    expect(screen.getByText("EURUSD · H1")).toBeInTheDocument();
    expect(screen.queryByTestId("chart-trade")).toBeNull();
    expect(current().map((r) => r.querySelector("td")?.textContent)).toEqual(["1"]);
  });
});
