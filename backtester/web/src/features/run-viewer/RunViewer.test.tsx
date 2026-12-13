import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { createChart, createSeriesMarkers, type SeriesMarker, type Time } from "lightweight-charts";
import { describe, expect, it, vi } from "vitest";
import { lw } from "./chartRecorder";
import {
  CHART,
  calls,
  chartApi,
  chartQueries,
  END,
  emit,
  LONG_THEN_SHORT,
  line,
  open,
  RUN,
  RUN_ID,
  registerRunViewerHooks,
  replies,
  START,
  T0,
  TITLE,
} from "./runViewerHarness";

vi.mock("lightweight-charts", () => import("./chartRecorder").then((m) => m.chartLibrary()));
registerRunViewerHooks();

describe("run viewer header", () => {
  it("AC-26: breadcrumb, title, tier, status and the meta line", async () => {
    open();
    expect(await screen.findByText(TITLE)).toBeInTheDocument();
    const crumbs = within(screen.getByRole("navigation", { name: "Breadcrumb" }));
    expect(crumbs.getByRole("link", { name: "Runs" })).toHaveAttribute("href", "/strategies");
    expect(crumbs.getByRole("link", { name: "sample_ma_cross" })).toHaveAttribute(
      "href",
      "/strategies/sample_ma_cross",
    );
    expect(crumbs.getByRole("link", { name: "eurusd_h1" })).toHaveAttribute(
      "href",
      "/strategies/sample_ma_cross/eurusd_h1",
    );
    expect(await screen.findByText("rare · 4")).toBeInTheDocument();
    expect(screen.getByText("✓ Completed")).toBeInTheDocument();
    expect(screen.getByText("Backtest · H1")).toBeInTheDocument();
    expect(screen.getByText("Times in America/New_York")).toBeInTheDocument();
    expect(
      screen.getByText("2025-03-01 00:00 server – 2025-07-01 00:00 server"),
    ).toBeInTheDocument();
    expect(
      screen.getByText("2025-02-28 17:00 -05:00 – 2025-06-30 17:00 -04:00"),
    ).toBeInTheDocument();
    expect(screen.getByText(RUN_ID)).toBeInTheDocument();
    expect(screen.getByText("Requested by admin · 2026-12-07 05:00 -05:00")).toBeInTheDocument();
  });

  it("AC-26: the meta line lists every timeframe of the run, in both languages", async () => {
    const info = (timeframe: string) => ({
      timeframe,
      count: 2,
      first_utc: null,
      last_utc: null,
      sha256: "d".repeat(64),
    });
    replies.run = [
      {
        status: 200,
        body: {
          ...RUN,
          record: { ...RUN.record, timeframes: [info("M1"), info("M5"), info("H1")] },
        },
      },
    ];
    open();
    expect(await screen.findByText("Backtest · M1, M5, H1")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "RU" }));
    expect(await screen.findByText("Бэктест · M1, M5, H1")).toBeInTheDocument();
  });

  it("AC-1, AC-26: the empty strategy name shows as -, with its tier", async () => {
    replies.run = [
      {
        status: 200,
        body: { ...RUN, record: { ...RUN.record, strategy: { ...RUN.record.strategy, name: "" } } },
      },
    ];
    replies.strategies = [
      {
        status: 200,
        body: {
          types: [
            {
              type: "sample_ma_cross",
              version: 1,
              runs: 4,
              strategies: [{ name: "-", config: null, runs: 4, tier: "rare" }],
            },
          ],
        },
      },
    ];
    open();
    expect(await screen.findByText("sample_ma_cross v1 · EURUSD · -")).toBeInTheDocument();
    expect(await screen.findByText("rare · 4")).toBeInTheDocument();
    const crumbs = within(screen.getByRole("navigation", { name: "Breadcrumb" }));
    expect(crumbs.getByRole("link", { name: "-" })).toHaveAttribute(
      "href",
      "/strategies/sample_ma_cross/-",
    );
  });

  it("AC-26, 6.7: UTC when the browser reports no zone", async () => {
    vi.spyOn(Intl.DateTimeFormat.prototype, "resolvedOptions").mockReturnValue({
      ...new Intl.DateTimeFormat("en-US", { timeZone: "UTC" }).resolvedOptions(),
      timeZone: undefined as unknown as string,
    });
    open();
    expect(await screen.findByText("Times in UTC")).toBeInTheDocument();
    expect(
      screen.getByText("2025-02-28 22:00 +00:00 – 2025-06-30 21:00 +00:00"),
    ).toBeInTheDocument();
  });

  it("AC-26: the tier badge comes from the strategies, and its failure is named", async () => {
    replies.strategies = [{ status: 503 }];
    open();
    expect(await screen.findByText(TITLE)).toBeInTheDocument();
    expect(await screen.findByText("Could not load strategies: 503")).toBeInTheDocument();
    expect(screen.queryByText("rare · 4")).not.toBeInTheDocument();
  });
});

describe("run viewer states", () => {
  it("AC-44: a run stored before charts says so, in the page's language, with no chart request", async () => {
    replies.run = [{ status: 200, body: { ...RUN, chart: false } }];
    open();
    expect(
      await screen.findByText("This run was stored before charts; run it again to chart it."),
    ).toBeInTheDocument();
    expect(screen.getByText(TITLE)).toBeInTheDocument();
    expect(calls).not.toContain("chart");
    expect(calls).not.toContain("trades");
  });

  it("AC-44: the same text in Russian", async () => {
    localStorage.setItem("bt.lang", "ru");
    replies.run = [{ status: 200, body: { ...RUN, chart: false } }];
    open();
    expect(
      await screen.findByText(
        "Этот запуск сохранён до появления графиков; запустите его снова, чтобы построить график.",
      ),
    ).toBeInTheDocument();
    expect(screen.getByText("✓ Завершён")).toBeInTheDocument();
  });

  it("AC-58: no trades draws the chart without markers and says so, in both languages", async () => {
    open();
    expect(await screen.findByText("No trades in this run.")).toBeInTheDocument();
    const el = screen.getByTestId("run-chart");
    await waitFor(() => expect(el.dataset.bars).toBe("2"));
    expect(el.dataset.markers).toBe("0");
  });

  it("AC-58: Russian", async () => {
    localStorage.setItem("bt.lang", "ru");
    open();
    expect(await screen.findByText("В этом запуске нет сделок.")).toBeInTheDocument();
  });

  it("B6-crowded-markers AC-12: the refused-orders strip comes right after the warning strip", async () => {
    const gaps = [
      { start_utc: "2025-03-03T05:00:00Z", end_utc: "2025-03-03T05:46:00Z", minutes: 46 },
    ];
    const refused_orders = [
      { reason: "insufficient_margin", count: 65917 },
      { reason: "unknown", count: 1 },
    ];
    replies.run = [{ status: 200, body: { ...RUN, quality: { gaps }, refused_orders } }];
    open();
    const strip = await screen.findByTestId("refused-strip");
    expect(strip).toHaveTextContent("⚠ Orders refused: 65,917 insufficient margin · 1 unknown");
    const warning = await screen.findByTestId("warning-strip");
    expect(warning.nextElementSibling).toBe(strip);
  });

  it("B6-crowded-markers AC-11, AC-12: no refused orders, no strip", async () => {
    open();
    expect(await screen.findByText(TITLE)).toBeInTheDocument();
    expect(screen.queryByTestId("refused-strip")).toBeNull();
  });

  it("a 422 from the chart endpoint shows its text with the header", async () => {
    const detail = "chart range too long: spans beyond D1";
    replies.chart = [{ status: 422, body: { detail } }];
    open();
    expect(await screen.findByText(detail)).toBeInTheDocument();
    expect(screen.getByText(TITLE)).toBeInTheDocument();
    expect(screen.queryByTestId("chart-area")).not.toBeInTheDocument();
  });

  it("AC-43: an unknown run is the Not found page, with a link to Runs", async () => {
    replies.run = [{ status: 404, body: { detail: `run not found: ${RUN_ID}` } }];
    open();
    expect(await screen.findByText("No run has this ID on this server.")).toBeInTheDocument();
    expect(screen.getByText(RUN_ID)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open Runs" })).toHaveAttribute("href", "/strategies");
    expect(calls).not.toContain("chart");
    expect(calls).not.toContain("trades");
  });

  it("AC-42: a cut-off ID is Not found with no request, and renders as text", async () => {
    const id = "<img src=x onerror=alert(1)>";
    open(encodeURIComponent(id));
    expect(
      await screen.findByText(
        "This is not a run ID: a run link ends with 26 letters and digits. It may be cut off.",
      ),
    ).toBeInTheDocument();
    expect(screen.getByText(id)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open Runs" })).toBeInTheDocument();
    expect(document.querySelector("img")).toBeNull();
    expect(calls).toEqual([]);
  });

  it("AC-42: a lower-case ID is not a run ID", async () => {
    open(RUN_ID.toLowerCase());
    expect(await screen.findByText(/This is not a run ID/)).toBeInTheDocument();
    expect(calls).toEqual([]);
  });

  it.each([
    [500, "500"],
    [503, "503"],
  ])(
    "AC-41: a %i keeps the layout, shows the status and Retry repeats the request",
    async (status, shown) => {
      replies.run = [{ status }, { status: 200, body: RUN }];
      open();
      expect(await screen.findByText(`Could not load run: ${shown}`)).toBeInTheDocument();
      expect(screen.getByRole("status")).toBeInTheDocument();
      await userEvent.click(screen.getByRole("button", { name: "Retry" }));
      expect(await screen.findByText(TITLE)).toBeInTheDocument();
    },
  );

  it("AC-41: no answer says so", async () => {
    replies.run = ["no answer"];
    open();
    expect(await screen.findByText("Could not load run: no answer")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Retry" })).toBeInTheDocument();
  });

  it("AC-41: the strip names the chart and Retry repeats only it", async () => {
    replies.chart = [{ status: 502 }, { status: 200, body: CHART }];
    open();
    expect(await screen.findByText("Could not load chart: 502")).toBeInTheDocument();
    expect(screen.getByText(TITLE)).toBeInTheDocument();
    const before = [...calls].sort();
    expect(before).toEqual(["chart", "equity", "orders", "run", "strategies", "trades"]);
    await userEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(await screen.findByTestId("chart-area")).toBeInTheDocument();
    expect([...calls].sort()).toEqual([
      "chart",
      "chart",
      "equity",
      "orders",
      "run",
      "strategies",
      "trades",
    ]);
  });

  it("AC-41: the Russian strip", async () => {
    localStorage.setItem("bt.lang", "ru");
    replies.run = [{ status: 500 }];
    open();
    expect(await screen.findByText("Не удалось загрузить запуск: 500")).toBeInTheDocument();
  });

  it("AC-40: skeletons while the run loads, no loading text", async () => {
    replies.run = ["pending"];
    open();
    expect(await screen.findByRole("status", { name: "Loading" })).toBeInTheDocument();
    expect(screen.queryByText(/Loading run/)).not.toBeInTheDocument();
  });

  it("AC-40: skeletons while the first chart range loads, under the header", async () => {
    replies.chart = ["pending"];
    open();
    expect(await screen.findByText(TITLE)).toBeInTheDocument();
    expect(screen.getByRole("status", { name: "Loading" })).toBeInTheDocument();
    expect(screen.queryByTestId("chart-area")).not.toBeInTheDocument();
  });
});

describe("run viewer chart", () => {
  it("AC-27: the first request is the whole period with one width either side", async () => {
    open();
    await screen.findByTestId("chart-area");
    const width = END - START;
    expect(chartQueries).toHaveLength(1);
    expect(Number(chartQueries[0]?.get("from"))).toBe(START - width);
    expect(Number(chartQueries[0]?.get("to"))).toBe(END + width);
  });

  it("AC-30: candlesticks, with the axis and crosshair in the browser's zone", async () => {
    open();
    const el = await screen.findByTestId("run-chart");
    await waitFor(() => expect(el.dataset.bars).toBe("2"));
    expect(createChart).toHaveBeenCalledTimes(1);
    const chart = chartApi();
    expect(chart.addSeries.mock.calls[0][0]).toBe("Candlestick");
    expect(chart.addSeries.mock.results[0]?.value.setData).toHaveBeenCalledWith([
      { time: T0, open: 1.04, high: 1.042, low: 1.039, close: 1.041 },
      { time: T0 + 3600, open: 1.041, high: 1.043, low: 1.04, close: 1.042 },
    ]);
    expect(chart.addSeries.mock.results[0]?.value.attachPrimitive).toHaveBeenCalledTimes(3);
    const options = vi.mocked(createChart).mock.calls[0]?.[1] as {
      localization: { timeFormatter: (t: number) => string };
      timeScale: { tickMarkFormatter: (t: number, kind: number, locale: string) => string };
    };
    // 2025-03-03 00:00 UTC is 2025-03-02 19:00 EST.
    expect(options.localization.timeFormatter(T0)).toBe("2025-03-02 19:00 -05:00");
    expect(options.timeScale.tickMarkFormatter(T0, 3, "en-US")).toBe("19:00");
  });

  it("AC-30: a marker at each entry and exit, on the bars holding them", async () => {
    replies.trades = [{ status: 200, body: { trades: LONG_THEN_SHORT } }];
    open();
    const el = await screen.findByTestId("run-chart");
    await waitFor(() => expect(el.dataset.markers).toBe("4"));
    const plugin = vi.mocked(createSeriesMarkers).mock.results[0]?.value as {
      setMarkers: { mock: { calls: [SeriesMarker<Time>[]][] } };
    };
    const drawn = plugin.setMarkers.mock.calls.at(-1)?.[0] ?? [];
    expect(drawn.map((m) => [m.time, m.shape, m.position, m.text])).toEqual([
      [T0, "arrowUp", "belowBar", "buy"],
      [T0 + 3600, "arrowDown", "aboveBar", "short"],
      [T0 + 3600, "circle", "atPriceMiddle", ""],
      [T0 + 3600, "circle", "atPriceMiddle", "exit ×2"],
    ]);
    expect(screen.queryByText("No trades in this run.")).not.toBeInTheDocument();
  });

  it("AC-30: markers are set after every other series' data, so the library's marker indexes hold", async () => {
    replies.trades = [{ status: 200, body: { trades: LONG_THEN_SHORT } }];
    // One row, two bars: the panes draw a point on every loaded bar (fixes-2026-12-13 AC-14).
    const equity = { time: [T0], balance: [1e5], drawdown_usd: [0] };
    replies.equity = [{ status: 200, body: equity }];
    open();
    const el = await screen.findByTestId("run-chart");
    await waitFor(() => expect(el.dataset.equity).toBe(String(CHART.bars.time.length)));
    const chart = chartApi();
    const others = chart.addSeries.mock.results.slice(1).map((r: { value: unknown }) => r.value);
    const plugin = vi.mocked(createSeriesMarkers).mock.results[0]?.value as {
      setMarkers: { mock: { invocationCallOrder: number[] } };
    };
    const last = (f: { mock: { invocationCallOrder: number[] } }) =>
      Math.max(0, ...f.mock.invocationCallOrder);
    const changes = [chart.removeSeries, ...others.map((s: { setData: never }) => s.setData)];
    expect(others.length).toBeGreaterThanOrEqual(2);
    expect(last(plugin.setMarkers)).toBeGreaterThan(Math.max(...changes.map(last)));
  });

  it("D-10: the price axis keeps the widest width drawn and never narrows", async () => {
    open();
    await screen.findByTestId("chart-area");
    await waitFor(() => expect(lw.onRange).not.toBeNull());
    const held = () =>
      chartApi()
        .applyOptions.mock.calls.map(
          ([o]: [{ rightPriceScale?: { minimumWidth?: number } }]) =>
            o.rightPriceScale?.minimumWidth,
        )
        .filter((w: number | undefined) => w !== undefined);
    lw.axisWidth = 80;
    await emit(0.2, 1.2);
    expect(held().at(-1)).toBe(80);
    lw.axisWidth = 72;
    await emit(0.25, 1.15);
    lw.axisWidth = 90;
    await emit(0.3, 1.1);
    expect(held()).toEqual([80, 90]);
  });

  it("each line element is a Line series titled with its name", async () => {
    const elements = [line("SMA 10", 1.0415), line("SMA 30", 1.041)];
    replies.chart = [{ status: 200, body: { ...CHART, elements } }];
    open();
    const el = await screen.findByTestId("run-chart");
    await waitFor(() => expect(el.dataset.lines).toBe("2"));
    const added = chartApi().addSeries.mock.calls.slice(1);
    expect(added.map(([type, o]: [string, { title: string }]) => [type, o.title])).toEqual([
      ["Line", "SMA 10"],
      ["Line", "SMA 30"],
    ]);
  });

  it("AC-28, plan 1.7: a pan inside the loaded range loads nothing", async () => {
    open();
    await waitFor(() => expect(lw.onRange).not.toBeNull());
    await screen.findByTestId("chart-area");
    await emit(0.2, 1.2);
    await new Promise((r) => setTimeout(r, 350));
    expect(chartQueries).toHaveLength(1);
  });

  it("AC-28: a range change the user didn't make puts the view back and loads nothing", async () => {
    open();
    await screen.findByTestId("chart-area");
    await waitFor(() => expect(lw.onRange).not.toBeNull());
    lw.visible.mockClear();
    await act(async () => lw.onRange?.({ from: -100, to: 1 }));
    expect(lw.visible.mock.calls.at(-1)?.[0]).toEqual({ from: START, to: END });
    await new Promise((r) => setTimeout(r, 350));
    expect(chartQueries).toHaveLength(1);
  });

  it("AC-28: a button press with no move is not an input; the next range change is put back", async () => {
    open();
    await screen.findByTestId("chart-area");
    await waitFor(() => expect(lw.onRange).not.toBeNull());
    lw.visible.mockClear();
    const el = screen.getByTestId("run-chart");
    fireEvent.pointerDown(el);
    fireEvent.pointerUp(el);
    await act(async () => lw.onRange?.({ from: -100, to: 1 }));
    expect(lw.visible.mock.calls.at(-1)?.[0]).toEqual({ from: START, to: END });
  });

  it("AC-92: after a wheel zoom, the reload's layout change keeps the zoomed range", async () => {
    open();
    await screen.findByTestId("chart-area");
    await waitFor(() => expect(lw.onRange).not.toBeNull());
    const range = { from: T0 + 0.5 * 3600, to: T0 + 3600 };
    const m15 = { ...CHART.bars, time: [T0 + 1800, T0 + 2700] };
    replies.chart = [{ status: 200, body: { ...CHART, timeframe: "M15", bars: m15 } }];
    await emit(0.5, 1);
    await waitFor(() => expect(chartQueries).toHaveLength(2));
    expect(await screen.findByText("EURUSD · M15")).toBeInTheDocument();
    // Within a second of the wheel, the layout reports indexes that would pan out of the loaded
    // range if they were the user's; there was no input since the reload.
    await new Promise((r) => setTimeout(r, 100));
    await act(async () => lw.onRange?.({ from: -100, to: 1 }));
    expect(lw.visible.mock.calls.at(-1)?.[0]).toEqual(range);
    await new Promise((r) => setTimeout(r, 350));
    expect(chartQueries).toHaveLength(2);
  });

  it("AC-28: a pan out of the loaded range loads the new range and keeps the bars meanwhile", async () => {
    open();
    const el = await screen.findByTestId("run-chart");
    await waitFor(() => expect(el.dataset.bars).toBe("2"));
    replies.chart = [{ status: 200, body: CHART }, "pending"];
    await emit(-100, 1);
    await waitFor(() => expect(chartQueries).toHaveLength(2));
    const first = T0 - 100 * 3600;
    const width = T0 + 3600 - first;
    expect(Number(chartQueries[1]?.get("from"))).toBe(first - width);
    expect(Number(chartQueries[1]?.get("to"))).toBe(T0 + 3600 + width);
    expect(screen.getByTestId("chart-area")).toBeInTheDocument();
    expect(el.dataset.bars).toBe("2");
    expect(screen.queryByRole("status")).not.toBeInTheDocument();
  });

  it("AC-28: a zoom loads again, once for a burst of changes (200 ms debounce)", async () => {
    open();
    await screen.findByTestId("chart-area");
    await waitFor(() => expect(lw.onRange).not.toBeNull());
    await emit(0, 0.8);
    await emit(0, 0.6);
    await emit(0, 0.5);
    expect(chartQueries).toHaveLength(1);
    await waitFor(() => expect(chartQueries).toHaveLength(2));
    await new Promise((r) => setTimeout(r, 300));
    expect(chartQueries).toHaveLength(2);
  });

  it("AC-28: after a load the same visible time range is restored", async () => {
    open();
    await screen.findByTestId("chart-area");
    await waitFor(() => expect(lw.onRange).not.toBeNull());
    await emit(-100, 1);
    const range = { from: T0 - 100 * 3600, to: T0 + 3600 };
    replies.chart = [{ status: 200, body: { ...CHART, from: range.from - 400000 } }];
    await waitFor(() => expect(chartQueries).toHaveLength(2));
    await waitFor(() => expect(lw.visible.mock.calls.at(-1)?.[0]).toEqual(range));
  });
});
