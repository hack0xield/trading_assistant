import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { createChart, createSeriesMarkers, type SeriesMarker, type Time } from "lightweight-charts";
import { describe, expect, it, vi } from "vitest";
import type { Trade } from "@/api/queries";
import { lw } from "./chartRecorder";
import {
  CHART,
  calls,
  chartApi,
  chartQueries,
  DAY,
  dragPrice,
  END,
  echo,
  emit,
  LONG_THEN_SHORT,
  line,
  open,
  quiet,
  RUN,
  registerRunViewerHooks,
  replies,
  START,
  scaleText,
  T0,
} from "./runViewerHarness";

vi.mock("lightweight-charts", () => import("./chartRecorder").then((m) => m.chartLibrary()));
registerRunViewerHooks();

describe("run viewer chart header", () => {
  it("AC-29: symbol, chart timeframe and the visible days", async () => {
    open();
    expect(await screen.findByText("EURUSD · H1")).toBeInTheDocument();
    expect(screen.getByText("2025-02-28 – 2025-06-30")).toBeInTheDocument();
  });

  it("AC-29: ‹ is disabled before the first trade, › goes to the next trade's span", async () => {
    replies.trades = [{ status: 200, body: { trades: LONG_THEN_SHORT } }];
    replies.chart = [echo()];
    open();
    const next = await screen.findByRole("button", { name: "Next trade" });
    await screen.findByTestId("chart-area");
    await emit(0, 1);
    await waitFor(() => expect(next).toBeEnabled());
    // The view's centre is 00:30, so the first trade is behind it and the short at 01:00 ahead.
    expect(screen.getByRole("button", { name: "Previous trade" })).toBeDisabled();
    await userEvent.click(next);
    // Entry and exit 01:00: no span, so 10 bars of the run's H1 either side (B6 AC-2), but only
    // one run bar lies to its left, so the view starts at the first bar, 00:00 (B6 AC-6).
    await waitFor(() =>
      expect(lw.visible.mock.calls.at(-1)?.[0]).toEqual({
        from: T0,
        to: T0 + 3600 + 36000,
      }),
    );
  });

  it("AC-29, B6 AC-7: a trade jump outside the loaded range loads its padded span and 4 days more", async () => {
    replies.trades = [{ status: 200, body: { trades: LONG_THEN_SHORT } }];
    open();
    const next = await screen.findByRole("button", { name: "Next trade" });
    await screen.findByTestId("chart-area");
    await emit(0, 1);
    await waitFor(() => expect(next).toBeEnabled());
    await userEvent.click(next);
    await waitFor(() => expect(chartQueries.length).toBeGreaterThanOrEqual(2));
    expect(Number(chartQueries.at(-1)?.get("from"))).toBe(T0 + 3600 - 36000 - 4 * DAY);
    expect(Number(chartQueries.at(-1)?.get("to"))).toBe(T0 + 3600 + 36000 + 4 * DAY);
  });

  it("AC-29: − and + double and halve the span around its centre, Whole run restores it", async () => {
    // − and + land on the answer to their own range (B6-one-paint AC-6).
    replies.chart = [echo()];
    open();
    await screen.findByTestId("chart-area");
    await emit(0, 40);
    const centre = T0 + 20 * 3600;
    await userEvent.click(screen.getByRole("button", { name: "Zoom out" }));
    await waitFor(() =>
      expect(lw.visible.mock.calls.at(-1)?.[0]).toEqual({
        from: centre - 40 * 3600,
        to: centre + 40 * 3600,
      }),
    );
    await emit(0, 40);
    await userEvent.click(screen.getByRole("button", { name: "Zoom in" }));
    await waitFor(() =>
      expect(lw.visible.mock.calls.at(-1)?.[0]).toEqual({
        from: centre - 10 * 3600,
        to: centre + 10 * 3600,
      }),
    );
    await userEvent.click(screen.getByRole("button", { name: "Whole run" }));
    expect(lw.visible.mock.calls.at(-1)?.[0]).toEqual({ from: START, to: END });
  });
});

describe("run viewer zoom and price scale", () => {
  it("AC-81, AC-83, AC-89: the run opens at Zoom 1.0× with Price auto and Auto disabled", async () => {
    open();
    await screen.findByTestId("chart-area");
    expect(scaleText()).toBe("Zoom 1.0× · Price auto");
    expect(screen.getByRole("button", { name: "Auto price scale" })).toBeDisabled();
  });

  it("AC-81, AC-82: a zoom shows its factor before any range loads", async () => {
    open();
    await screen.findByTestId("chart-area");
    await waitFor(() => expect(lw.onRange).not.toBeNull());
    // One H1 bar of the period 2025-02-28 22:00 – 2025-06-30 21:00: 122 days less an hour.
    await emit(0, 1);
    expect(scaleText()).toBe("Zoom 2,927× · Price auto");
    expect(chartQueries).toHaveLength(1);
  });

  it("AC-84, AC-85: a price-axis drag shows Price <f>× and enables Auto, which turns it back", async () => {
    open();
    await screen.findByTestId("chart-area");
    await waitFor(() => expect(lw.onRange).not.toBeNull());
    await emit(0, 1);
    // The two visible bars span 1.039–1.043 (0.004); the manual range is 0.002.
    dragPrice(1.04, 1.042);
    expect(scaleText()).toBe("Zoom 2,927× · Price 2.0×");
    const auto = screen.getByRole("button", { name: "Auto price scale" });
    expect(auto).toBeEnabled();
    await userEvent.click(auto);
    expect(lw.autoScale).toBe(true);
    expect(scaleText()).toBe("Zoom 2,927× · Price auto");
    expect(auto).toBeDisabled();
  });

  it("AC-86: − and + keep a manual price scale; AC-85: Whole run turns auto-scale back on", async () => {
    replies.chart = [echo()];
    open();
    await screen.findByTestId("chart-area");
    await waitFor(() => expect(lw.onRange).not.toBeNull());
    await emit(0, 40);
    dragPrice(1.04, 1.042);
    const centre = T0 + 20 * 3600;
    await userEvent.click(screen.getByRole("button", { name: "Zoom out" }));
    await waitFor(() =>
      expect(lw.visible.mock.calls.at(-1)?.[0]).toEqual({
        from: centre - 40 * 3600,
        to: centre + 40 * 3600,
      }),
    );
    expect(lw.autoScale).toBe(false);
    await userEvent.click(screen.getByRole("button", { name: "Zoom in" }));
    await waitFor(() =>
      expect(lw.visible.mock.calls.at(-1)?.[0]).toEqual({
        from: centre - 20 * 3600,
        to: centre + 20 * 3600,
      }),
    );
    expect(lw.autoScale).toBe(false);
    expect(scaleText()).toMatch(/Price 2\.0×$/);
    await userEvent.click(screen.getByRole("button", { name: "Whole run" }));
    expect(lw.autoScale).toBe(true);
    expect(scaleText()).toBe("Zoom 1.0× · Price auto");
  });

  it("AC-85: › and ‹ turn the price auto-scale back on", async () => {
    replies.trades = [{ status: 200, body: { trades: LONG_THEN_SHORT } }];
    replies.chart = [echo()];
    open();
    const next = await screen.findByRole("button", { name: "Next trade" });
    await screen.findByTestId("chart-area");
    await emit(0, 1);
    await waitFor(() => expect(next).toBeEnabled());
    dragPrice(1.04, 1.042);
    await userEvent.click(next);
    await waitFor(() => expect(lw.autoScale).toBe(true));
    expect(scaleText()).toMatch(/Price auto$/);
    dragPrice(1.04, 1.042);
    const previous = screen.getByRole("button", { name: "Previous trade" });
    await waitFor(() => expect(previous).toBeEnabled());
    await userEvent.click(previous);
    await waitFor(() => expect(lw.autoScale).toBe(true));
    expect(scaleText()).toMatch(/Price auto$/);
  });

  it("AC-84: Russian texts keep the same factor format", async () => {
    localStorage.setItem("bt.lang", "ru");
    open();
    await screen.findByTestId("chart-area");
    await waitFor(() => expect(lw.onRange).not.toBeNull());
    await emit(0, 1);
    dragPrice(1.04, 1.042);
    expect(scaleText()).toBe("Масштаб 2,927× · Цена 2.0×");
    expect(screen.getByRole("button", { name: "Авто масштаб цены" })).toBeEnabled();
  });
});

describe("run viewer trade stepping", () => {
  const trade = (from: number): Trade => ({
    ...(LONG_THEN_SHORT[0] as Trade),
    entry_time: `2025-06-10T${from}:00:00Z`,
    exit_time: `2025-06-10T${from + 1}:00:00Z`,
  });
  const secs = (h: number) => Date.parse(`2025-06-10T${h}:00:00Z`) / 1000;

  it("AC-29: pressing › and ‹ several times steps through consecutive close trades one at a time", async () => {
    replies.trades = [{ status: 200, body: { trades: [10, 12, 14, 16].map(trade) } }];
    replies.chart = [echo()];
    open();
    const next = await screen.findByRole("button", { name: "Next trade" });
    const previous = screen.getByRole("button", { name: "Previous trade" });
    await waitFor(() => expect(next).toBeEnabled());
    const centre = () => {
      const v = lw.visible.mock.calls.at(-1)?.[0] as { from: number; to: number };
      return (v.from + v.to) / 2;
    };
    for (const h of [10, 12, 14, 16]) {
      await userEvent.click(next);
      await waitFor(() => expect(centre()).toBe(secs(h) + 1800));
    }
    expect(next).toBeDisabled();
    for (const h of [14, 12, 10]) {
      await userEvent.click(previous);
      await waitFor(() => expect(centre()).toBe(secs(h) + 1800));
    }
    expect(previous).toBeDisabled();
  });
});

describe("run viewer equal-time trades", () => {
  const mk = (a: string, b: string): Trade => ({
    ...(LONG_THEN_SHORT[0] as Trade),
    entry_time: `2025-06-10T${a}:00Z`,
    exit_time: `2025-06-10T${b}:00Z`,
  });
  const secs = (h: number) => Date.parse(`2025-06-10T${String(h).padStart(2, "0")}:00:00Z`) / 1000;

  it("AC-29: › steps A, B, C, D and ‹ steps C, B, A when trades share a time", async () => {
    const trades = [
      mk("08:00", "10:00"),
      mk("10:00", "10:00"),
      mk("10:00", "10:00"),
      mk("14:00", "15:00"),
    ];
    replies.trades = [{ status: 200, body: { trades } }];
    replies.chart = [echo()];
    open();
    const next = await screen.findByRole("button", { name: "Next trade" });
    const previous = screen.getByRole("button", { name: "Previous trade" });
    await waitFor(() => expect(next).toBeEnabled());
    const centre = () => {
      const v = lw.visible.mock.calls.at(-1)?.[0] as { from: number; to: number };
      return (v.from + v.to) / 2;
    };
    const mids = [secs(9), secs(10), secs(10), secs(14) + 1800];
    for (const m of mids) {
      await userEvent.click(next);
      await waitFor(() => expect(centre()).toBe(m));
    }
    expect(next).toBeDisabled();
    for (const m of [mids[2], mids[1], mids[0]]) {
      await userEvent.click(previous);
      await waitFor(() => expect(centre()).toBe(m));
    }
    expect(previous).toBeDisabled();
  });

  it("AC-29: each trade once both ways while the load after each press changes the timeframe", async () => {
    const trades = [
      mk("08:00", "10:00"),
      mk("10:00", "10:00"),
      mk("10:00", "10:00"),
      mk("14:00", "15:00"),
    ];
    replies.run = [{ status: 200, body: { ...RUN, record: { ...RUN.record, timeframe: "M1" } } }];
    replies.trades = [{ status: 200, body: { trades } }];
    // As the server's rule would: H1 for the whole run, M1 for a jump's load of 8 days and more,
    // M5 for a shorter range; a placed jump loads nothing after it (B6-one-paint AC-3).
    replies.chart = [echo((width) => (width > 30 * DAY ? "H1" : width > 7 * DAY ? "M1" : "M5"))];
    open();
    const next = await screen.findByRole("button", { name: "Next trade" });
    const previous = screen.getByRole("button", { name: "Previous trade" });
    await waitFor(() => expect(next).toBeEnabled());
    expect(screen.getByText("EURUSD · H1")).toBeInTheDocument();
    const centre = () => {
      const v = lw.visible.mock.calls.at(-1)?.[0] as { from: number; to: number };
      return (v.from + v.to) / 2;
    };
    // Each jump lands on M1 bars, the answer to its own range: a request the first time, the held
    // answer when the trade is visited again (B6-one-paint AC-4); a jump to the equal-time trade
    // the view shows, unmoved since, does nothing (B6 AC-13).
    const presses: [HTMLElement, number, boolean][] = [
      [next, secs(9), true],
      [next, secs(10), true],
      [next, secs(10), false],
      [next, secs(14) + 1800, true],
      [previous, secs(10), false],
      [previous, secs(10), false],
      [previous, secs(9), false],
    ];
    for (const [button, m, loads] of presses) {
      const before = chartQueries.length;
      await userEvent.click(button);
      expect(await screen.findByText("EURUSD · M1")).toBeInTheDocument();
      await waitFor(() => expect(centre()).toBe(m));
      await quiet();
      expect(chartQueries).toHaveLength(before + (loads ? 1 : 0));
      expect(screen.getByText("EURUSD · M1")).toBeInTheDocument();
      expect(centre()).toBe(m);
    }
    expect(previous).toBeDisabled();
    expect(chartQueries).toHaveLength(4);
  });
});

describe("run viewer empty range", () => {
  it("a loaded range with no bars does not turn the logical range into times", async () => {
    replies.chart = [
      {
        status: 200,
        body: { ...CHART, bars: { time: [], open: [], high: [], low: [], close: [] } },
      },
    ];
    open();
    await screen.findByTestId("chart-area");
    await waitFor(() => expect(lw.onRange).not.toBeNull());
    await emit(0, 1);
    await new Promise((r) => setTimeout(r, 350));
    expect(chartQueries.every((q) => Number(q.get("from")) > 0)).toBe(true);
  });
});

describe("run viewer zoom in floor", () => {
  it("+ is disabled when halving would leave fewer than 10 bars of the lowest timeframe", async () => {
    open();
    await screen.findByTestId("chart-area");
    const zoomIn = screen.getByRole("button", { name: "Zoom in" });
    await emit(0, 19); // 19 H1 bars: half is 9.5 bars
    await waitFor(() => expect(zoomIn).toBeDisabled());
    await emit(0, 21);
    await waitFor(() => expect(zoomIn).toBeEnabled());
  });
});

describe("run viewer failed range", () => {
  it("AC-41, AC-28: after a pan, a 5xx for the new range and Retry keep the chart and its view", async () => {
    open();
    const el = await screen.findByTestId("run-chart");
    await waitFor(() => expect(el.dataset.bars).toBe("2"));
    replies.chart = [{ status: 503 }];
    await emit(-100, 1);
    expect(await screen.findByText("Could not load chart: 503")).toBeInTheDocument();
    expect(screen.getByTestId("run-chart")).toBe(el);
    replies.chart = [{ status: 200, body: CHART }];
    const range = { from: T0 - 100 * 3600, to: T0 + 3600 };
    await userEvent.click(screen.getByRole("button", { name: "Retry" }));
    await waitFor(() => expect(screen.queryByRole("alert")).not.toBeInTheDocument());
    expect(screen.getByTestId("run-chart")).toBe(el);
    expect(vi.mocked(createChart)).toHaveBeenCalledTimes(1);
    await waitFor(() => expect(lw.visible.mock.calls.at(-1)?.[0]).toEqual(range));
  });
});

describe("run viewer widest view", () => {
  const idx = (t: number) => (t - T0) / 3600;
  const zoomOut = () => screen.getByRole("button", { name: "Zoom out" });

  it("AC-28, AC-29: − from half the period gives exactly the whole period, then is disabled", async () => {
    // The whole period lands on the run's opening answer (B6-one-paint AC-7).
    replies.chart = [echo()];
    open();
    await screen.findByTestId("chart-area");
    const quarter = (END - START) / 4;
    await emit(idx(START + quarter), idx(END - quarter));
    await waitFor(() => expect(zoomOut()).toBeEnabled());
    await userEvent.click(zoomOut());
    expect(lw.visible.mock.calls.at(-1)?.[0]).toEqual({ from: START, to: END });
    await waitFor(() => expect(zoomOut()).toBeDisabled());
  });

  it("AC-28: a view wider than the whole period is put back to it", async () => {
    open();
    await screen.findByTestId("chart-area");
    await emit(idx(START - 1000000), idx(END + 1000000));
    await waitFor(() =>
      expect(lw.visible.mock.calls.at(-1)?.[0]).toEqual({ from: START, to: END }),
    );
    expect(zoomOut()).toBeDisabled();
  });

  it("AC-41, AC-28: a 422 for a later range keeps the chart and shows the strip", async () => {
    open();
    const el = await screen.findByTestId("run-chart");
    await waitFor(() => expect(el.dataset.bars).toBe("2"));
    replies.chart = [{ status: 422, body: { detail: "range too long for one chart: 1–2" } }];
    await emit(-100, 1);
    expect(await screen.findByText("Could not load chart: 422")).toBeInTheDocument();
    expect(screen.getByTestId("run-chart")).toBe(el);
    expect(vi.mocked(createChart)).toHaveBeenCalledTimes(1);
    expect(screen.getByRole("button", { name: "Retry" })).toBeInTheDocument();
  });
});

describe("run viewer language", () => {
  it("AC-18: the pane titles follow a language switch with the chart loaded", async () => {
    replies.equity = [
      {
        status: 200,
        body: { time: [T0, T0 + 3600], balance: [100000, 100010], drawdown_usd: [0, 5] },
      },
    ];
    open();
    const el = await screen.findByTestId("run-chart");
    await waitFor(() => expect(el.dataset.equity).toBe(String(CHART.bars.time.length)));
    const drawn = (chartApi().addSeries.mock.results as { value: Record<string, unknown> }[]).map(
      (r) => r.value as { options: { title?: string }; applyOptions: ReturnType<typeof vi.fn> },
    );
    const equity = drawn.find((x) => x.options.title === "Equity, USD");
    const drawdown = drawn.find((x) => x.options.title === "Drawdown, USD");
    expect(equity).toBeDefined();
    expect(drawdown).toBeDefined();
    await userEvent.click(screen.getByRole("button", { name: "RU" }));
    await waitFor(() => {
      expect(equity?.applyOptions).toHaveBeenLastCalledWith({ title: "Капитал, USD" });
      expect(drawdown?.applyOptions).toHaveBeenLastCalledWith({ title: "Просадка, USD" });
    });
    await userEvent.click(screen.getByRole("button", { name: "EN" }));
    await waitFor(() =>
      expect(equity?.applyOptions).toHaveBeenLastCalledWith({ title: "Equity, USD" }),
    );
  });
});

describe("run viewer phone legend sheet", () => {
  it("7.4: focus moves into the sheet, Tab stays inside, and Done returns it to the button", async () => {
    open();
    await screen.findByTestId("chart-area");
    const opener = screen.getByRole("button", { name: "Legend" });
    await userEvent.click(opener);
    const dialog = await screen.findByRole("dialog", { name: "Legend" });
    await waitFor(() => expect(dialog).toContainElement(document.activeElement as HTMLElement));
    const buttons = dialog.querySelectorAll<HTMLElement>(
      'button:not([disabled]), [role="checkbox"]',
    );
    const last = buttons[buttons.length - 1] as HTMLElement;
    const first = buttons[0] as HTMLElement;
    expect(first).toHaveFocus();
    last.focus();
    await userEvent.tab();
    expect(first).toHaveFocus();
    await userEvent.tab({ shift: true });
    expect(last).toHaveFocus();
    await userEvent.click(within(dialog).getByRole("button", { name: "Done" }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(opener).toHaveFocus();
  });
});

describe("run viewer theme", () => {
  it("AC-54: the chart's colours follow the theme switch", async () => {
    const root = document.documentElement;
    const vars = {
      "--surface": ["#ffffff", "#111316"],
      "--foreground": ["#101010", "#f0f0f0"],
      "--loss": ["#aa0000", "#ff5555"],
      "--element-1": ["#0000aa", "#5555ff"],
    } as const;
    const set = (i: 0 | 1) => {
      for (const [name, pair] of Object.entries(vars)) root.style.setProperty(name, pair[i]);
    };
    set(0);
    replies.chart = [{ status: 200, body: { ...CHART, elements: [line("SMA 10", 1.0415)] } }];
    replies.equity = [
      {
        status: 200,
        body: { time: [T0, T0 + 3600], balance: [100000, 100010], drawdown_usd: [0, 5] },
      },
    ];
    open();
    const el = await screen.findByTestId("run-chart");
    await waitFor(() => expect(el.dataset.equity).toBe(String(CHART.bars.time.length)));
    const chart = chartApi();
    const last = () => chart.applyOptions.mock.calls.at(-1)[0].layout.background.color;
    expect(last()).toBe("#ffffff");
    type Drawn = {
      options: { title?: string; color?: string };
      applyOptions: ReturnType<typeof vi.fn>;
    };
    const drawn = () => (chart.addSeries.mock.results as { value: Drawn }[]).map((r) => r.value);
    const find = (title: string) => drawn().filter((x) => x.options.title === title);
    const equity = find("Equity, USD")[0] as Drawn;
    const drawdown = find("Drawdown, USD")[0] as Drawn;
    const lastOf = (x: Drawn) =>
      x.applyOptions.mock.calls
        .map((c) => c[0])
        .filter((o) => !("title" in o))
        .at(-1);
    expect(lastOf(equity)).toMatchObject({ color: "#101010" });
    expect(lastOf(drawdown)).toMatchObject({ lineColor: "#aa0000" });
    expect(find("SMA 10").at(-1)?.options.color).toBe("#0000aa");
    set(1);
    root.classList.add("dark");
    await waitFor(() => expect(last()).toBe("#111316"));
    await waitFor(() => expect(lastOf(equity)).toMatchObject({ color: "#f0f0f0" }));
    expect(lastOf(drawdown)).toMatchObject({ lineColor: "#ff5555" });
    expect(find("SMA 10").at(-1)?.options.color).toBe("#5555ff");
    for (const name of Object.keys(vars)) root.style.removeProperty(name);
  });
});

describe("run viewer legend and panes", () => {
  it("AC-36: no equity curve says so in place of the panes", async () => {
    open();
    expect(await screen.findByText("No equity curve stored for this run.")).toBeInTheDocument();
  });

  it("AC-38, AC-55, AC-56: rows start checked, hide and show without a request, Show all", async () => {
    open();
    const el = await screen.findByTestId("run-chart");
    await waitFor(() => expect(el.dataset.bars).toBe("2"));
    expect(el.dataset.hidden).toBe("");
    const asked = calls.length;
    await userEvent.click(screen.getByRole("checkbox", { name: "Equity" }));
    await userEvent.click(screen.getByRole("checkbox", { name: "Exits" }));
    expect(el.dataset.hidden).toBe("equity,exit");
    expect(screen.getByRole("checkbox", { name: "Exits" })).not.toBeChecked();
    await userEvent.click(screen.getByRole("checkbox", { name: "Exits" }));
    expect(el.dataset.hidden).toBe("equity");
    await userEvent.click(screen.getByRole("button", { name: "Show all" }));
    expect(el.dataset.hidden).toBe("");
    expect(
      screen.getAllByRole("checkbox").every((b) => b.getAttribute("aria-checked") === "true"),
    ).toBe(true);
    expect(calls.length).toBe(asked);
  });
});

describe("run viewer legend hides merged markers", () => {
  it("AC-4, AC-38: unchecking Exits leaves the entry markers and their counts", async () => {
    replies.trades = [{ status: 200, body: { trades: LONG_THEN_SHORT } }];
    open();
    const el = await screen.findByTestId("run-chart");
    await waitFor(() => expect(el.dataset.markers).toBe("4"));
    await userEvent.click(screen.getByRole("checkbox", { name: "Exits" }));
    const plugin = vi.mocked(createSeriesMarkers).mock.results[0]?.value as {
      setMarkers: { mock: { calls: [SeriesMarker<Time>[]][] } };
    };
    const drawn = plugin.setMarkers.mock.calls.at(-1)?.[0] ?? [];
    expect(drawn.map((m) => m.text)).toEqual(["buy", "short"]);
    expect(el.dataset.markers).toBe("4");
  });
});

describe("run viewer rows move the chart", () => {
  const row = {
    level: "info",
    source: "run",
    message: "Hello",
    trade: null,
    order_id: null,
    signal: null,
  };

  it("AC-26: a trade row, by click or Enter, moves the chart as › does and stays highlighted", async () => {
    replies.trades = [{ status: 200, body: { trades: LONG_THEN_SHORT } }];
    replies.chart = [echo()];
    open();
    const rows = await screen.findAllByRole("row", { name: /Short/ });
    await userEvent.click(rows[0] as HTMLElement);
    // No span: 10 bars of the run's H1 either side (B6 AC-2); on the left only the first bar,
    // so the view starts there (B6 AC-6).
    await waitFor(() =>
      expect(lw.visible.mock.calls.at(-1)?.[0]).toEqual({
        from: T0,
        to: T0 + 3600 + 36000,
      }),
    );
    expect(screen.getByRole("row", { name: /Short/ })).toHaveAttribute("aria-current", "true");
    expect(screen.getByTestId("chart-trade")).toHaveTextContent("#2 of 2");
    // Another row takes the highlight; Enter on it moves the chart again.
    lw.visible.mockClear();
    const first = screen.getAllByRole("row").find((r) => /Long/.test(r.textContent ?? ""));
    (first as HTMLElement).focus();
    await userEvent.keyboard("{Enter}");
    await waitFor(() =>
      expect(lw.visible.mock.calls.at(-1)?.[0]).toEqual({
        from: T0,
        to: T0 + 3600 + 36000,
      }),
    );
    expect(first).toHaveAttribute("aria-current", "true");
    expect(screen.getByRole("row", { name: /Short/ })).not.toHaveAttribute("aria-current");
  });

  it("AC-27: a log row centres the view on its time, 10 bars each side", async () => {
    replies.log = [{ status: 200, body: [{ ...row, time: "2025-03-03T02:00:00Z" }] as never }];
    replies.chart = [echo()];
    open();
    await screen.findByTestId("chart-area");
    await userEvent.click(await screen.findByRole("tab", { name: /^Log/ }));
    await userEvent.click(await screen.findByText("Hello"));
    // Two run bars lie to its left, so the view starts at the first (B6 AC-6).
    await waitFor(() =>
      expect(lw.visible.mock.calls.at(-1)?.[0]).toEqual({
        from: T0,
        to: T0 + 7200 + 36000,
      }),
    );
    expect(screen.queryByTestId("chart-trade")).toBeNull();
  });
});
