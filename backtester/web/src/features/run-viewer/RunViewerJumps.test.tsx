import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import type { Trade } from "@/api/queries";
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
  RUN,
  registerRunViewerHooks,
  replies,
  START,
  scaleText,
  T0,
} from "./runViewerHarness";

vi.mock("lightweight-charts", () => import("./chartRecorder").then((m) => m.chartLibrary()));
registerRunViewerHooks();

describe("run viewer jumps (B6-chart-jumps)", () => {
  const logRow = (time: string) => ({
    time,
    level: "info",
    source: "run",
    message: "Hello",
    trade: null,
    order_id: null,
    signal: null,
  });
  // A log row at 02:00 of the first bar's day: 10 bars of the run's H1, 36,000 s, either side,
  // but only 2 run bars lie to its left, so the view starts at the first bar, T0 (AC-6).
  const AT = T0 + 7200;
  const VIEW = { from: T0, to: AT + 36000 };
  const last = () => lw.visible.mock.calls.at(-1)?.[0];
  // The views placed, apart from re-placing the whole period the run opened with: a redraw puts
  // the unmoved view back, which is no move.
  const moves = () =>
    lw.visible.mock.calls
      .map(([v]) => v as { from: number; to: number })
      .filter((v) => v.from !== START || v.to !== END);
  // One placement: every move is to `view`.
  const once = (view: { from: number; to: number }) =>
    moves().every((v) => v.from === view.from && v.to === view.to);
  const logHello = async () => {
    await userEvent.click(await screen.findByRole("tab", { name: /^Log/ }));
    return screen.findByText("Hello");
  };
  const firstRow = async (tab: RegExp) => {
    await userEvent.click(await screen.findByRole("tab", { name: tab }));
    const panel = await screen.findByRole("tabpanel");
    await waitFor(() => expect(within(panel).getAllByRole("row").length).toBeGreaterThan(1));
    return within(panel).getAllByRole("row")[1] as HTMLElement;
  };
  const opened = async () => {
    open();
    const el = await screen.findByTestId("run-chart");
    await waitFor(() => expect(el.dataset.bars).toBe("2"));
  };

  it("AC-1: an order, a signal and a log row each show their time with 10 bars of the run's H1 either side", async () => {
    const one = (value: unknown) => [value];
    replies.orders = [
      {
        status: 200,
        body: {
          orders: {
            ...Object.fromEntries(Object.keys(ORDERS).map((k) => [k, one(null)])),
            order_id: [1],
            time: [T0 + 7200],
            event: ["filled"],
            type: ["market"],
            side: ["buy"],
          },
        },
      },
    ];
    replies.signals = [
      {
        status: 200,
        body: {
          signals: [{ number: 1, time: "2025-03-03T03:00:00Z", name: "x", price: 1, text: null }],
        },
      },
    ];
    replies.log = [{ status: 200, body: [logRow("2025-03-03T04:00:00Z")] as never }];
    replies.chart = [echo()];
    await opened();
    // Fewer than 10 run bars lie left of each row, so each view starts at the first bar (AC-6).
    const around = (t: number) => ({ from: T0, to: t + 36000 });
    await userEvent.click(await firstRow(/^Orders/));
    await waitFor(() => expect(last()).toEqual(around(T0 + 7200)));
    await userEvent.click(await firstRow(/^Signals/));
    await waitFor(() => expect(last()).toEqual(around(T0 + 10800)));
    await userEvent.click(await logHello());
    await waitFor(() => expect(last()).toEqual(around(T0 + 14400)));
  });

  it("AC-2: a trade of 48 h pads by half its span, from ‹ and from its row", async () => {
    const entry = Date.parse("2025-03-04T00:00:00Z") / 1000;
    const exit = Date.parse("2025-03-06T00:00:00Z") / 1000;
    const long = {
      ...(LONG_THEN_SHORT[0] as Trade),
      entry_time: "2025-03-04T00:00:00Z",
      exit_time: "2025-03-06T00:00:00Z",
    };
    replies.trades = [{ status: 200, body: { trades: [long] } }];
    replies.chart = [echo()];
    await opened();
    // Half of 48 h is 24 h, longer than 10 H1 bars.
    const view = { from: entry - DAY, to: exit + DAY };
    const previous = screen.getByRole("button", { name: "Previous trade" });
    await waitFor(() => expect(previous).toBeEnabled());
    await userEvent.click(previous);
    await waitFor(() => expect(last()).toEqual(view));
    // The admin's own zoom ends that jump, so the row moves the chart again.
    await emit(0, 1);
    lw.visible.mockClear();
    await userEvent.click((await screen.findAllByRole("row", { name: /Long/ }))[0] as HTMLElement);
    await waitFor(() => expect(last()).toEqual(view));
  });

  it("AC-3: a run with M1 and H4 pads by 10 H4 bars, 144,000 s", async () => {
    const info = (timeframe: string) => ({
      timeframe,
      count: 2,
      first_utc: null,
      last_utc: null,
      sha256: "d".repeat(64),
    });
    const record = { ...RUN.record, timeframe: "M1", timeframes: [info("M1"), info("H4")] };
    replies.run = [{ status: 200, body: { ...RUN, record } }];
    replies.log = [{ status: 200, body: [logRow("2025-03-03T02:00:00Z")] as never }];
    replies.chart = [echo()];
    await opened();
    await userEvent.click(await logHello());
    // On the left the view starts at the first bar (AC-6).
    await waitFor(() => expect(last()).toEqual({ from: T0, to: AT + 144000 }));
  });

  it("AC-6: a period that starts and ends without bars: the view ends at the run's first bar's open and last bar's close", async () => {
    // The period runs from Friday 2025-02-28 22:00 to 2025-06-30 21:00; the run's only bars are
    // the H1 bars of 00:00 and 01:00 on Monday 2025-03-03.
    const bars = { ...RUN.record.bars, last_utc: "2025-03-03T01:00:00Z" };
    replies.run = [{ status: 200, body: { ...RUN, record: { ...RUN.record, bars } } }];
    replies.log = [{ status: 200, body: [logRow("2025-03-03T01:00:00Z")] as never }];
    replies.chart = [echo()];
    await opened();
    await userEvent.click(await logHello());
    // One bar on each side of 01:00, not 10: 00:00 to the 01:00 bar's close.
    await waitFor(() => expect(last()).toEqual({ from: T0, to: T0 + 7200 }));
  });

  it("AC-7, AC-8, AC-9: a jump past the loaded bars loads its range, keeps the view and price scale meanwhile, then moves once with auto-scale on", async () => {
    replies.log = [{ status: 200, body: [logRow("2025-03-03T02:00:00Z")] as never }];
    const jump = held(echo());
    replies.chart = [{ status: 200, body: CHART }, jump.reply, echo()];
    await opened();
    dragPrice(1.04, 1.042);
    const price = lw.priceRange;
    lw.visible.mockClear();
    await userEvent.click(await logHello());
    await waitFor(() => expect(chartQueries).toHaveLength(2));
    expect(Number(chartQueries[1]?.get("from"))).toBe(AT - 36000 - 4 * DAY);
    expect(Number(chartQueries[1]?.get("to"))).toBe(AT + 36000 + 4 * DAY);
    await new Promise((r) => setTimeout(r, 50));
    expect(moves()).toEqual([]);
    expect(lw.autoScale).toBe(false);
    expect(lw.priceRange).toEqual(price);
    jump.release();
    await waitFor(() => expect(last()).toEqual(VIEW));
    expect(once(VIEW)).toBe(true);
    expect(lw.autoScale).toBe(true);
    expect(scaleText()).toMatch(/Price auto$/);
  });

  it("AC-10: with fine bars loaded around it, a jump moves the view at once with no load", async () => {
    replies.log = [{ status: 200, body: [logRow("2025-03-03T02:00:00Z")] as never }];
    replies.chart = [echo()];
    await opened();
    await userEvent.click(await logHello());
    expect(last()).toEqual(VIEW);
    expect(chartQueries).toHaveLength(1);
  });

  it("AC-11: a wheel zoom while a jump waits drops it, so a covering answer doesn't place it", async () => {
    replies.log = [{ status: 200, body: [logRow("2025-03-03T02:00:00Z")] as never }];
    const wide = {
      ...CHART,
      timeframe: "M30",
      from: START - 30 * DAY,
      to: END + 30 * DAY,
      bars: { ...CHART.bars, time: [T0, T0 + 1800] },
    };
    replies.chart = [{ status: 200, body: CHART }, "pending", { status: 200, body: wide }];
    await opened();
    await userEvent.click(await logHello());
    await waitFor(() => expect(chartQueries).toHaveLength(2));
    await emit(0, 0.5);
    // The load after the zoom answers M30 bars that reach past the jump's load either side.
    await waitFor(() => expect(chartQueries).toHaveLength(3));
    expect(await screen.findByText("EURUSD · M30")).toBeInTheDocument();
    expect(lw.visible.mock.calls.some(([v]) => v.from === VIEW.from && v.to === VIEW.to)).toBe(
      false,
    );
    expect(last()).toEqual({ from: T0, to: T0 + 1800 });
  });

  it("AC-11: Whole run while a jump waits drops it, so its own answer doesn't place it", async () => {
    replies.log = [{ status: 200, body: [logRow("2025-03-03T02:00:00Z")] as never }];
    const jump = held(echo("M30"));
    replies.chart = [{ status: 200, body: CHART }, jump.reply, "pending"];
    await opened();
    await userEvent.click(await logHello());
    await waitFor(() => expect(chartQueries).toHaveLength(2));
    await userEvent.click(screen.getByRole("button", { name: "Whole run" }));
    jump.release();
    // The jump's answer, M30 bars that cover its load, is drawn and keeps the whole period.
    expect(await screen.findByText("EURUSD · M30")).toBeInTheDocument();
    await new Promise((r) => setTimeout(r, 50));
    expect(moves()).toEqual([]);
    expect(last()).toEqual({ from: START, to: END });
  });

  it("AC-12: a failed load keeps the jump waiting, and Retry's answer places it", async () => {
    replies.log = [{ status: 200, body: [logRow("2025-03-03T02:00:00Z")] as never }];
    replies.chart = [{ status: 200, body: CHART }, { status: 500 }, echo()];
    await opened();
    lw.visible.mockClear();
    await userEvent.click(await logHello());
    const strip = await screen.findByRole("alert");
    expect(strip).toHaveTextContent("Could not load chart: 500");
    expect(moves()).toEqual([]);
    await userEvent.click(within(strip).getByRole("button", { name: "Retry" }));
    await waitFor(() => expect(last()).toEqual(VIEW));
    expect(once(VIEW)).toBe(true);
  });

  it("AC-13: the same row again neither moves the view nor loads", async () => {
    replies.log = [{ status: 200, body: [logRow("2025-03-03T02:00:00Z")] as never }];
    replies.chart = [{ status: 200, body: CHART }, echo()];
    await opened();
    lw.visible.mockClear();
    const hello = await logHello();
    await userEvent.click(hello);
    // The jump's own load, then the one after its placed view (7.1).
    await waitFor(() => expect(chartQueries).toHaveLength(3));
    await waitFor(() => expect(last()).toEqual(VIEW));
    expect(once(VIEW)).toBe(true);
    lw.visible.mockClear();
    await userEvent.click(hello);
    await new Promise((r) => setTimeout(r, 350));
    expect(lw.visible).not.toHaveBeenCalled();
    expect(chartQueries).toHaveLength(3);
  });

  it("6.11: two quick › presses while the first jump waits go two trades on", async () => {
    const trade = (h: number): Trade => ({
      ...(LONG_THEN_SHORT[0] as Trade),
      entry_time: `2025-06-10T${h}:00:00Z`,
      exit_time: `2025-06-10T${h + 1}:00:00Z`,
    });
    const secs = (h: number) => Date.parse(`2025-06-10T${h}:00:00Z`) / 1000;
    replies.trades = [{ status: 200, body: { trades: [10, 12, 14, 16].map(trade) } }];
    replies.chart = [{ status: 200, body: CHART }, "pending", echo()];
    await opened();
    const next = screen.getByRole("button", { name: "Next trade" });
    await waitFor(() => expect(next).toBeEnabled());
    await userEvent.click(next);
    await waitFor(() => expect(chartQueries).toHaveLength(2));
    await userEvent.click(next);
    await waitFor(() => expect(chartQueries).toHaveLength(3));
    expect(Number(chartQueries[2]?.get("from"))).toBe(secs(12) - 36000 - 4 * DAY);
    expect(screen.getByTestId("chart-trade")).toHaveTextContent("#2 of 4");
    // The 12:00 trade, 1 h, with 10 H1 bars either side.
    await waitFor(() => expect(last()).toEqual({ from: secs(12) - 36000, to: secs(13) + 36000 }));
  });

  it("AC-11, B2-run-viewer AC-62: Whole run while a › jump waits forgets its trade, so the next › counts from the centre", async () => {
    const trade = (h: number): Trade => ({
      ...(LONG_THEN_SHORT[0] as Trade),
      entry_time: `2025-06-10T${h}:00:00Z`,
      exit_time: `2025-06-10T${h + 1}:00:00Z`,
    });
    const secs = (h: number) => Date.parse(`2025-06-10T${h}:00:00Z`) / 1000;
    replies.trades = [{ status: 200, body: { trades: [10, 12, 14, 16].map(trade) } }];
    const jump = held(echo("M30"));
    replies.chart = [{ status: 200, body: CHART }, jump.reply, "pending"];
    await opened();
    const next = screen.getByRole("button", { name: "Next trade" });
    await waitFor(() => expect(next).toBeEnabled());
    // From the whole period's centre, › goes to the first trade, 10:00.
    await userEvent.click(next);
    await waitFor(() => expect(chartQueries).toHaveLength(2));
    expect(screen.getByTestId("chart-trade")).toHaveTextContent("#1 of 4");
    await userEvent.click(screen.getByRole("button", { name: "Whole run" }));
    jump.release();
    expect(await screen.findByText("EURUSD · M30")).toBeInTheDocument();
    // The jump never set a view, so the header shows no trade and nothing moved.
    expect(screen.queryByTestId("chart-trade")).toBeNull();
    expect(moves()).toEqual([]);
    // The next › counts from the centre again: the 10:00 trade, placed at once on the M30 bars
    // its answer drew, not the 12:00 trade after it.
    await userEvent.click(next);
    await waitFor(() => expect(last()).toEqual({ from: secs(10) - 36000, to: secs(11) + 36000 }));
    expect(screen.getByTestId("chart-trade")).toHaveTextContent("#1 of 4");
  });
});
