import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { createChart, createSeriesMarkers, type SeriesMarker, type Time } from "lightweight-charts";
import { createMemoryRouter, RouterProvider } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Chart, Run, Trade } from "@/api/queries";
import { routes } from "@/routes";

const RUN_ID = "01JFZ0000000000000000000AB";

// B1-minimal-chart plan 2.6: a 2025-03-01..2025-06-30 run on MetaQuotes-Demo.
const RUN: Run = {
  record: {
    run_id: RUN_ID,
    created_utc: "2026-12-07T10:00:00Z",
    strategy: { type: "sample_ma_cross", version: "1" },
    engine_version: "1",
    app_version: "1a2b3c4",
    account: { login: 5012345, server: "MetaQuotes-Demo" },
    broker_profile: { id: "metaquotes-demo", sha256: "a".repeat(64) },
    instrument: { symbol: "EURUSD", digits: 5, contract_size: 100000, currency_profit: "USD" },
    timeframe: "H1",
    period: {
      from: "2025-03-01",
      to: "2025-06-30",
      start_utc: "2025-02-28T22:00:00Z",
      end_utc: "2025-06-30T21:00:00Z",
    },
    config: { type: "sample_ma_cross" },
    config_sha256: "b".repeat(64),
    seed: 0,
    bars: {
      count: 2,
      first_utc: "2025-03-03T00:00:00Z",
      last_utc: "2025-03-03T01:00:00Z",
      sha256: "c".repeat(64),
    },
  },
  metrics: {
    trades: 0,
    wins: 0,
    win_rate: null,
    net_points: 0,
    net_usd: 0,
    starting_balance: 100000,
    final_balance: 100000,
    max_drawdown_points: 0,
    max_drawdown_usd: 0,
  },
  chart: true,
};
const CHART: Chart = {
  bars: {
    time: [1740960000, 1740963600],
    open: [1.04, 1.041],
    high: [1.042, 1.043],
    low: [1.039, 1.04],
    close: [1.041, 1.042],
  },
  elements: [],
};
const TRADES: { trades: Trade[] } = { trades: [] };

type Reply = { status: number; body?: unknown } | "no answer" | "pending";
let replies: Record<string, Reply[]>;
let calls: string[];

function reply(endpoint: string): Reply {
  const queue = replies[endpoint] ?? [];
  return (queue.length > 1 ? queue.shift() : queue[0]) ?? { status: 500 };
}

beforeEach(() => {
  calls = [];
  replies = {
    run: [{ status: 200, body: RUN }],
    chart: [{ status: 200, body: CHART }],
    trades: [{ status: 200, body: TRADES }],
  };
  vi.spyOn(Intl.DateTimeFormat.prototype, "resolvedOptions").mockReturnValue({
    ...new Intl.DateTimeFormat().resolvedOptions(),
    timeZone: "America/New_York",
  });
  vi.stubGlobal(
    "fetch",
    vi.fn(async (request: Request) => {
      const path = new URL(request.url).pathname;
      const endpoint = path.endsWith("/chart")
        ? "chart"
        : path.endsWith("/trades")
          ? "trades"
          : "run";
      calls.push(endpoint);
      const r = reply(endpoint);
      if (r === "no answer") throw new TypeError("Failed to fetch");
      if (r === "pending") return new Promise<Response>(() => {});
      return new Response(JSON.stringify(r.body ?? { detail: "boom" }), {
        status: r.status,
        headers: { "Content-Type": "application/json" },
      });
    }),
  );
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  vi.mocked(createChart).mockClear();
  vi.mocked(createSeriesMarkers).mockClear();
});

const LONG_THEN_SHORT: Trade[] = [
  {
    direction: "long",
    entry_time: "2025-03-03T00:00:00Z",
    entry_price: 1.04,
    exit_time: "2025-03-03T01:00:00Z",
    exit_price: 1.041,
    volume: 1,
    points: 10,
    usd: 100,
    exit_reason: "signal",
  },
  {
    direction: "short",
    entry_time: "2025-03-03T01:00:00Z",
    entry_price: 1.041,
    exit_time: "2025-03-03T01:00:00Z",
    exit_price: 1.042,
    volume: 1,
    points: -10,
    usd: -100,
    exit_reason: "end_of_run",
  },
];

function open(runId = RUN_ID) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <RouterProvider router={createMemoryRouter(routes, { initialEntries: [`/runs/${runId}`] })} />
    </QueryClientProvider>,
  );
}

describe("run viewer", () => {
  it("AC-23: header with strategy, symbol, timeframe, zone and both periods", async () => {
    open();
    expect(await screen.findByText("sample_ma_cross 1 · EURUSD H1")).toBeInTheDocument();
    expect(screen.getByText("Times in America/New_York")).toBeInTheDocument();
    expect(
      screen.getByText("2025-03-01 00:00 server – 2025-07-01 00:00 server"),
    ).toBeInTheDocument();
    expect(
      screen.getByText("2025-02-28 17:00 -05:00 – 2025-06-30 17:00 -04:00"),
    ).toBeInTheDocument();
    expect(await screen.findByTestId("chart-area")).toBeInTheDocument();
  });

  it("AC-23, 6.7: UTC when the browser reports no zone", async () => {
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

  it("AC-27: a run stored before charts says so and fetches no chart data", async () => {
    replies.run = [{ status: 200, body: { ...RUN, chart: false } }];
    open();
    expect(
      await screen.findByText("This run was stored before charts; run it again to chart it."),
    ).toBeInTheDocument();
    expect(screen.getByText("sample_ma_cross 1 · EURUSD H1")).toBeInTheDocument();
    expect(calls).toEqual(["run"]);
  });

  it("AC-29: a 422 from the chart endpoint shows its text with the header", async () => {
    const detail = "run has 250000 bars; charts above 200,000 bars come with range loading";
    replies.chart = [{ status: 422, body: { detail } }];
    open();
    expect(await screen.findByText(detail)).toBeInTheDocument();
    expect(screen.getByText("sample_ma_cross 1 · EURUSD H1")).toBeInTheDocument();
    expect(screen.queryByTestId("chart-area")).not.toBeInTheDocument();
  });

  it("AC-30: an unknown run is not found", async () => {
    replies.run = [{ status: 404, body: { detail: `run not found: ${RUN_ID}` } }];
    open();
    expect(await screen.findByText(`Run ${RUN_ID} not found.`)).toBeInTheDocument();
    expect(calls).toEqual(["run"]);
  });

  it("AC-30: untrusted IDs render as text", async () => {
    const id = "<img src=x onerror=alert(1)>";
    replies.run = [{ status: 404 }];
    open(encodeURIComponent(id));
    expect(await screen.findByText(`Run ${id} not found.`)).toBeInTheDocument();
    expect(document.querySelector("img")).toBeNull();
  });

  it.each([
    [500, "500"],
    [503, "503"],
  ])("AC-31: a %i shows the status and Retry repeats the request", async (status, shown) => {
    replies.run = [{ status }, { status: 200, body: RUN }];
    open();
    expect(await screen.findByText(`Could not load run ${RUN_ID}: ${shown}`)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(await screen.findByText("sample_ma_cross 1 · EURUSD H1")).toBeInTheDocument();
  });

  it("AC-31: no answer says so", async () => {
    replies.run = ["no answer"];
    open();
    expect(await screen.findByText(`Could not load run ${RUN_ID}: no answer`)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Retry" })).toBeInTheDocument();
  });

  it("AC-31: Retry repeats only the failed requests", async () => {
    replies.chart = [{ status: 502 }, { status: 200, body: CHART }];
    open();
    expect(await screen.findByText(`Could not load run ${RUN_ID}: 502`)).toBeInTheDocument();
    expect(screen.getByText("sample_ma_cross 1 · EURUSD H1")).toBeInTheDocument();
    expect([...calls].sort()).toEqual(["chart", "run", "trades"]);
    await userEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(await screen.findByTestId("chart-area")).toBeInTheDocument();
    expect([...calls].sort()).toEqual(["chart", "chart", "run", "trades"]);
  });

  it("AC-24: candlesticks, with the axis and crosshair in the browser's zone", async () => {
    open();
    const el = await screen.findByTestId("run-chart");
    await waitFor(() => expect(el.dataset.bars).toBe("2"));
    expect(createChart).toHaveBeenCalledTimes(1);
    const chart = vi.mocked(createChart).mock.results[0]?.value;
    const [type] = chart.addSeries.mock.calls[0];
    expect(type).toBe("Candlestick");
    const candles = chart.addSeries.mock.results[0]?.value;
    expect(candles.setData).toHaveBeenCalledWith([
      { time: 1740960000, open: 1.04, high: 1.042, low: 1.039, close: 1.041 },
      { time: 1740963600, open: 1.041, high: 1.043, low: 1.04, close: 1.042 },
    ]);
    const options = vi.mocked(createChart).mock.calls[0]?.[1] as {
      localization: { timeFormatter: (t: number) => string };
      timeScale: { tickMarkFormatter: (t: number, kind: number, locale: string) => string };
    };
    // 2025-03-03 00:00 UTC is 2025-03-02 19:00 EST.
    expect(options.localization.timeFormatter(1740960000)).toBe("2025-03-02 19:00 -05:00");
    expect(options.timeScale.tickMarkFormatter(1740960000, 3, "en-US")).toBe("19:00");
  });

  it("AC-25, 6.4: a marker at each entry and exit", async () => {
    replies.trades = [{ status: 200, body: { trades: LONG_THEN_SHORT } }];
    open();
    const el = await screen.findByTestId("run-chart");
    await waitFor(() => expect(el.dataset.markers).toBe("4"));
    const plugin = vi.mocked(createSeriesMarkers).mock.results[0]?.value as {
      setMarkers: { mock: { calls: [SeriesMarker<Time>[]][] } };
    };
    const drawn = plugin.setMarkers.mock.calls.at(-1)?.[0] ?? [];
    expect(drawn.map((m) => [m.time, m.shape, m.position])).toEqual([
      [1740960000, "arrowUp", "belowBar"],
      [1740963600, "circle", "atPriceMiddle"],
      [1740963600, "arrowDown", "aboveBar"],
      [1740963600, "circle", "atPriceMiddle"],
    ]);
    expect(screen.queryByText("No trades in this run.")).not.toBeInTheDocument();
  });

  it("AC-26: each element is a line titled with its name", async () => {
    const elements = [
      { name: "SMA 10", time: [1740963600], value: [1.0415] },
      { name: "SMA 30", time: [1740963600], value: [1.041] },
    ];
    replies.chart = [{ status: 200, body: { ...CHART, elements } }];
    open();
    const el = await screen.findByTestId("run-chart");
    await waitFor(() => expect(el.dataset.lines).toBe("2"));
    const chart = vi.mocked(createChart).mock.results[0]?.value;
    const added = chart.addSeries.mock.calls.slice(1);
    expect(added.map(([type, o]: [string, { title: string }]) => [type, o.title])).toEqual([
      ["Line", "SMA 10"],
      ["Line", "SMA 30"],
    ]);
    const sma10 = chart.addSeries.mock.results[1]?.value;
    expect(sma10.setData).toHaveBeenCalledWith([{ time: 1740963600, value: 1.0415 }]);
  });

  it("AC-28: no trades draws the chart without markers and says so", async () => {
    open();
    expect(await screen.findByText("No trades in this run.")).toBeInTheDocument();
    const el = screen.getByTestId("run-chart");
    await waitFor(() => expect(el.dataset.bars).toBe("2"));
    expect(el.dataset.markers).toBe("0");
  });

  it("AC-32: loading the run", async () => {
    replies.run = ["pending"];
    open();
    expect(await screen.findByText(`Loading run ${RUN_ID}…`)).toBeInTheDocument();
  });

  it("AC-32: loading the chart data shows the header and the loading text", async () => {
    replies.chart = ["pending"];
    open();
    expect(await screen.findByText("sample_ma_cross 1 · EURUSD H1")).toBeInTheDocument();
    expect(screen.getByText(`Loading run ${RUN_ID}…`)).toBeInTheDocument();
    expect(screen.queryByTestId("chart-area")).not.toBeInTheDocument();
  });
});
