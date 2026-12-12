import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { createChart, createSeriesMarkers, type SeriesMarker, type Time } from "lightweight-charts";
import { createMemoryRouter, RouterProvider } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Chart, Run, Strategies, Trade } from "@/api/queries";
import { TIMEFRAME_SECONDS } from "@/chart/range";
import { I18nProvider } from "@/lib/i18n";
import { routes } from "@/routes";

// The chart library needs a canvas; this recorder keeps what the viewer asked of it (plan 1.15).
// `visible` gets each placed view as times: the chart places a logical range of its candles, read
// back here with the candles last set, as the library shows it. The right price scale keeps its
// mode and its manual range in `autoScale` and `priceRange`.
const lw = vi.hoisted(() => ({
  onRange: null as null | ((r: { from: number; to: number } | null) => void),
  onClick: null as null | ((p: { time?: number; point?: { x: number; y: number } }) => void),
  visible: vi.fn(),
  times: [] as number[],
  autoScale: true,
  priceRange: null as null | { from: number; to: number },
  axisWidth: 0,
}));
vi.mock("lightweight-charts", async () => {
  const { indexTime } = await import("@/chart/range");
  const seconds = () => {
    const [a, b] = lw.times;
    return a !== undefined && b !== undefined ? b - a : 3600;
  };
  const at = (i: number) => Math.round(indexTime(lw.times, i, seconds()) * 1000) / 1000;
  const series = (type: string, options: unknown) => ({
    type,
    options,
    setData: vi.fn((data: { time: number }[]) => {
      if (type === "Candlestick") lw.times = data.map((d) => d.time);
    }),
    applyOptions: vi.fn(),
    attachPrimitive: vi.fn(),
    detachPrimitive: vi.fn(),
  });
  return {
    CandlestickSeries: "Candlestick",
    LineSeries: "Line",
    AreaSeries: "Area",
    createChart: vi.fn(() => ({
      panes: () => [],
      subscribeCrosshairMove: vi.fn(),
      subscribeClick: (cb: typeof lw.onClick) => {
        lw.onClick = cb;
      },
      addSeries: vi.fn(series),
      removeSeries: vi.fn(),
      applyOptions: vi.fn(),
      timeScale: () => ({
        subscribeVisibleLogicalRangeChange: (cb: typeof lw.onRange) => {
          lw.onRange = cb;
        },
        setVisibleLogicalRange: (r: { from: number; to: number }) =>
          lw.visible({ from: at(r.from), to: at(r.to) }),
        getVisibleLogicalRange: () => ({ from: 0, to: 1 }),
      }),
      priceScale: () => ({
        width: () => lw.axisWidth,
        options: () => ({ autoScale: lw.autoScale, scaleMargins: { top: 0.2, bottom: 0.1 } }),
        getVisibleRange: () => lw.priceRange,
        setVisibleRange: (r: { from: number; to: number }) => {
          lw.autoScale = false;
          lw.priceRange = r;
        },
        setAutoScale: (on: boolean) => {
          lw.autoScale = on;
        },
      }),
      remove: vi.fn(),
    })),
    createSeriesMarkers: vi.fn(() => ({ setMarkers: vi.fn() })),
  };
});

const RUN_ID = "01JFZ8M3QK7T2V9C4XWB6N5RDX";
const START = Date.parse("2025-02-28T22:00:00Z") / 1000;
const END = Date.parse("2025-06-30T21:00:00Z") / 1000;
const T0 = 1740960000; // 2025-03-03 00:00 UTC

// A 2025-03-01..2025-06-30 run on MetaQuotes-Demo.
const RUN: Run = {
  record: {
    run_id: RUN_ID,
    created_utc: "2026-12-07T10:00:00Z",
    strategy: { type: "sample_ma_cross", version: 1, name: "eurusd_h1" },
    requester: "admin",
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
      // The last H1 bar closes at the period end; the first opens 50 h after the period start.
      last_utc: "2025-06-30T20:00:00Z",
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
  refused_orders: [],
};
const STRATEGIES: Strategies = {
  types: [
    {
      type: "sample_ma_cross",
      version: 1,
      runs: 4,
      strategies: [{ name: "eurusd_h1", config: null, runs: 4, tier: "rare" }],
    },
  ],
};
const CHART: Chart = {
  timeframe: "H1",
  from: T0,
  to: T0 + 7200,
  bars: {
    time: [T0, T0 + 3600],
    open: [1.04, 1.041],
    high: [1.042, 1.043],
    low: [1.039, 1.04],
    close: [1.041, 1.042],
  },
  elements: [],
};
const line = (name: string, value: number) => ({
  name,
  kind: "line" as const,
  has_final: false,
  used: { time: [T0 + 3600], value: [value] },
  final: { time: [] },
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
    initial_sl: null,
    initial_tp: null,
    number: 1,
    ambiguous: false,
    r: null,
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
    initial_sl: null,
    initial_tp: null,
    number: 2,
    ambiguous: false,
    r: null,
  },
];

const ORDERS = {
  order_id: [],
  time: [],
  event: [],
  type: [],
  side: [],
  volume: [],
  price: [],
  sl: [],
  tp: [],
  expires: [],
  oco: [],
  fill_price: [],
  reason: [],
};

/** A chart reply that answers the range it is asked for, as the server does, with two bars of
 * `timeframe` from T0: a waiting jump is placed only on a chart whose `from` and `to` cover its
 * load (plan 1.6). A function picks the timeframe from the asked width. */
const echo = (timeframe: string | ((width: number) => string) = "H1") => ({
  status: 200,
  body: (q: URLSearchParams): Chart => {
    const from = Number(q.get("from"));
    const to = Number(q.get("to"));
    const tf = typeof timeframe === "function" ? timeframe(to - from) : timeframe;
    const time = [T0, T0 + (TIMEFRAME_SECONDS[tf] ?? 3600)];
    return { ...CHART, timeframe: tf, from, to, bars: { ...CHART.bars, time } };
  },
});
/** A reply held back until `release()`. */
const held = (r: { status: number; body?: unknown }) => {
  let release = () => {};
  const gate = new Promise((done) => {
    release = () => done(null);
  });
  return { reply: { ...r, gate }, release: () => release() };
};
const DAY = 86400;

// A reply waits for its `gate` when it has one; a function `body` answers the query it gets.
type Reply = { status: number; body?: unknown; gate?: Promise<unknown> } | "no answer" | "pending";
let replies: Record<string, Reply[]>;
let calls: string[];
let chartQueries: URLSearchParams[];
// The tabs' paged table requests, in order.
let pages: URL[];

function reply(endpoint: string): Reply {
  const queue = replies[endpoint] ?? [];
  return (queue.length > 1 ? queue.shift() : queue[0]) ?? { status: 500 };
}

beforeEach(() => {
  calls = [];
  chartQueries = [];
  pages = [];
  lw.onRange = null;
  lw.onClick = null;
  lw.visible.mockClear();
  lw.times = [];
  lw.autoScale = true;
  lw.priceRange = null;
  lw.axisWidth = 0;
  replies = {
    run: [{ status: 200, body: RUN }],
    strategies: [{ status: 200, body: STRATEGIES }],
    chart: [{ status: 200, body: CHART }],
    trades: [{ status: 200, body: { trades: [] } }],
    orders: [{ status: 200, body: { orders: ORDERS } }],
    equity: [{ status: 200, body: { time: [], balance: [], drawdown_usd: [] } }],
  };
  vi.spyOn(Intl.DateTimeFormat.prototype, "resolvedOptions").mockReturnValue({
    ...new Intl.DateTimeFormat().resolvedOptions(),
    timeZone: "America/New_York",
  });
  vi.stubGlobal(
    "fetch",
    vi.fn(async (request: Request) => {
      const url = new URL(request.url);
      // The warning strip's log request and the access probe are not part of what these tests count.
      if (url.pathname.endsWith("/log")) {
        const rows = (replies.log?.at(-1) as { body?: unknown[] } | undefined)?.body ?? [];
        return Response.json({
          recorded: true,
          counts: { info: rows.length, warning: 0, error: 0 },
          log: rows,
          total: rows.length,
        });
      }
      if (url.pathname.endsWith("/access")) return Response.json({ writes: false });
      // The tabs' paged table requests (with `limit`) are not the chart's requests either.
      // They answer the page asked for (`offset`, `limit`, `sort`) of the last reply's rows; a
      // `tradesPage` queue, when set, answers the trades pages' status first.
      if (url.searchParams.has("limit")) {
        const name = url.pathname.split("/").at(-1) ?? "";
        pages.push(url);
        if (name === "trades" && replies.tradesPage) {
          const r = reply("tradesPage");
          if (r === "pending") return new Promise<Response>(() => {});
          if (typeof r === "object" && r.status !== 200)
            return Response.json({ detail: "boom" }, { status: r.status });
        }
        const last = replies[name]?.at(-1);
        const ok = typeof last === "object" && last.status === 200;
        const rows = ok ? ((last.body as Record<string, unknown[]>)[name] ?? []) : [];
        const offset = Number(url.searchParams.get("offset") ?? 0);
        const limit = Number(url.searchParams.get("limit"));
        const desc = url.searchParams.get("sort") === "desc";
        const page = (list: unknown[]) =>
          (desc ? [...list].reverse() : list).slice(offset, offset + limit);
        // Orders come as columns: their count is the length of one.
        const total = Array.isArray(rows)
          ? rows.length
          : ((rows as { time: [] }).time?.length ?? 0);
        const body = Array.isArray(rows)
          ? page(rows)
          : Object.fromEntries(Object.entries(rows).map(([k, v]) => [k, page(v as unknown[])]));
        return Response.json({ [name]: body, total });
      }
      const endpoint = url.pathname.endsWith("/chart")
        ? "chart"
        : url.pathname.endsWith("/trades")
          ? "trades"
          : url.pathname.endsWith("/orders")
            ? "orders"
            : url.pathname.endsWith("/equity")
              ? "equity"
              : url.pathname.endsWith("/strategies")
                ? "strategies"
                : "run";
      calls.push(endpoint);
      if (endpoint === "chart") chartQueries.push(url.searchParams);
      const r = reply(endpoint);
      if (r === "no answer") throw new TypeError("Failed to fetch");
      if (r === "pending") return new Promise<Response>(() => {});
      await r.gate;
      const body = typeof r.body === "function" ? r.body(url.searchParams) : r.body;
      return new Response(JSON.stringify(body ?? { detail: "boom" }), {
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
  localStorage.clear();
  document.documentElement.classList.remove("dark");
});

function open(runId = RUN_ID) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <I18nProvider>
      <QueryClientProvider client={client}>
        <RouterProvider
          router={createMemoryRouter(routes, { initialEntries: [`/runs/${runId}`] })}
        />
      </QueryClientProvider>
    </I18nProvider>,
  );
}

const TITLE = "sample_ma_cross v1 · EURUSD · eurusd_h1";
const chartApi = () => vi.mocked(createChart).mock.results[0]?.value;
// A range change counts as the user's only after an input that came after the chart's own last
// change (plan 1.4): a wheel, then the library's logical-range change.
const emit = async (from: number, to: number) => {
  fireEvent.wheel(screen.getByTestId("run-chart"));
  await act(async () => lw.onRange?.({ from, to }));
};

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
    const equity = { time: [T0, T0 + 3600], balance: [1e5, 99_900], drawdown_usd: [0, 100] };
    replies.equity = [{ status: 200, body: equity }];
    open();
    const el = await screen.findByTestId("run-chart");
    await waitFor(() => expect(el.dataset.equity).toBe("2"));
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
    open();
    await screen.findByTestId("chart-area");
    await emit(0, 40);
    const centre = T0 + 20 * 3600;
    await userEvent.click(screen.getByRole("button", { name: "Zoom out" }));
    expect(lw.visible.mock.calls.at(-1)?.[0]).toEqual({
      from: centre - 40 * 3600,
      to: centre + 40 * 3600,
    });
    await emit(0, 40);
    await userEvent.click(screen.getByRole("button", { name: "Zoom in" }));
    expect(lw.visible.mock.calls.at(-1)?.[0]).toEqual({
      from: centre - 10 * 3600,
      to: centre + 10 * 3600,
    });
    await userEvent.click(screen.getByRole("button", { name: "Whole run" }));
    expect(lw.visible.mock.calls.at(-1)?.[0]).toEqual({ from: START, to: END });
  });
});

// A drag on the price axis that leaves the scale manual over `from`–`to`, as the library does.
const dragPrice = (from: number, to: number) => {
  fireEvent.pointerDown(screen.getByTestId("run-chart"));
  lw.autoScale = false;
  lw.priceRange = { from, to };
  fireEvent.mouseMove(document);
  fireEvent.pointerUp(document);
};
const scaleText = () => screen.getByTestId("chart-scale").textContent;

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
    open();
    await screen.findByTestId("chart-area");
    await waitFor(() => expect(lw.onRange).not.toBeNull());
    await emit(0, 40);
    dragPrice(1.04, 1.042);
    await userEvent.click(screen.getByRole("button", { name: "Zoom out" }));
    expect(lw.autoScale).toBe(false);
    await userEvent.click(screen.getByRole("button", { name: "Zoom in" }));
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
    // and M5 for the load after each placed view, so each press changes the timeframe twice.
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
    // The run's M1 pads by 10 minutes, so H1 and M5 bars are too coarse and each jump loads,
    // except one to the equal-time trade the view shows, unmoved since (B6 AC-13).
    const presses: [HTMLElement, number, boolean][] = [
      [next, secs(9), true],
      [next, secs(10), true],
      [next, secs(10), false],
      [next, secs(14) + 1800, true],
      [previous, secs(10), true],
      [previous, secs(10), false],
      [previous, secs(9), true],
    ];
    for (const [button, m, loads] of presses) {
      const before = chartQueries.length;
      await userEvent.click(button);
      if (loads) {
        expect(await screen.findByText("EURUSD · M1")).toBeInTheDocument();
        expect(centre()).toBe(m);
        // The load after the placed view answers M5 and restores the same view.
        expect(await screen.findByText("EURUSD · M5")).toBeInTheDocument();
        // A revisited view shows its cached bars before the refetch it starts is counted.
        await waitFor(() => expect(chartQueries).toHaveLength(before + 2));
      }
      expect(centre()).toBe(m);
    }
    expect(previous).toBeDisabled();
    expect(chartQueries).toHaveLength(11);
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
    await waitFor(() => expect(el.dataset.equity).toBe("2"));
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
    await waitFor(() => expect(el.dataset.equity).toBe("2"));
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
    await clickBar(barOf(55));
    await waitFor(() => expect(lastPage()).toBe("desc 0"));
    await waitFor(() => expect(highlighted()).toEqual(["55"]));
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
    await userEvent.click(screen.getByRole("button", { name: "Next trade" }));
    await waitFor(() => expect(lastPage()).toBe("desc 0"));
    await waitFor(() => expect(highlighted()).toEqual(["11"]));
  });

  it("6.7, 6.14: a failed page shows its strip, and Retry shows the row highlighted and scrolled", async () => {
    replies.tradesPage = [{ status: 200 }, { status: 500 }, { status: 200 }];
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
  // Releases the held load and waits until its bars are drawn: the redraw places a view.
  const answer = async (load: { release: () => void }) => {
    load.release();
    await waitFor(() => expect(lw.visible).toHaveBeenCalled());
    await new Promise((r) => setTimeout(r, 50));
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
    // The jump's own load, then the one after its placed view (B6-chart-jumps 7.1).
    await waitFor(() => expect(chartQueries).toHaveLength(3));
    await new Promise((r) => setTimeout(r, 300));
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
    expect(await screen.findByText("EURUSD · M30")).toBeInTheDocument();
    expect(screen.queryByTestId("chart-trade")).toBeNull();
    expect(current().map((r) => r.querySelector("td")?.textContent)).toEqual(["1"]);
  });
});
