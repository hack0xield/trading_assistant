import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen } from "@testing-library/react";
import { createChart, createSeriesMarkers } from "lightweight-charts";
import { createMemoryRouter, RouterProvider } from "react-router";
import { afterEach, beforeEach, vi } from "vitest";
import type { Chart, Run, Strategies, Trade } from "@/api/queries";
import { TIMEFRAME_SECONDS } from "@/chart/range";
import { I18nProvider } from "@/lib/i18n";
import { routes } from "@/routes";
import { lw } from "./chartRecorder";

export const RUN_ID = "01JFZ8M3QK7T2V9C4XWB6N5RDX";
export const START = Date.parse("2025-02-28T22:00:00Z") / 1000;
export const END = Date.parse("2025-06-30T21:00:00Z") / 1000;
export const T0 = 1740960000; // 2025-03-03 00:00 UTC

// A 2025-03-01..2025-06-30 run on MetaQuotes-Demo.
export const RUN: Run = {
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
  position: null,
  open_positions: null,
  terminal_off_since: null,
  stop_requested: null,
};
/** A running M1 live run with no bar yet, as the API answers it (live-start AC-9): started
 * 2026-12-14 08:00:27.345, its period ending at its start, no bars and the metrics of no trades. */
export const NO_BAR_START = "2026-12-14T08:00:27.345Z";
export const NO_BAR_RUN: Run = {
  ...RUN,
  record: {
    ...RUN.record,
    mode: "live",
    status: "running",
    timeframe: "M1",
    period: {
      from: "2026-12-14",
      to: "2026-12-14",
      start_utc: NO_BAR_START,
      end_utc: NO_BAR_START,
    },
    bars: { count: 0, first_utc: null, last_utc: null, sha256: "c".repeat(64) },
    live: {
      warmup_from: "2026-12-01",
      started_utc: NO_BAR_START,
      ended_utc: null,
      ended: null,
      error: null,
      magic: 1,
    },
  },
};
export const STRATEGIES: Strategies = {
  types: [
    {
      type: "sample_ma_cross",
      version: 1,
      runs: 4,
      strategies: [{ name: "eurusd_h1", config: null, runs: 4, tier: "rare", saved: null }],
    },
  ],
};
export const CHART: Chart = {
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
export const line = (name: string, value: number) => ({
  name,
  kind: "line" as const,
  has_final: false,
  used: { time: [T0 + 3600], value: [value] },
  final: { time: [] },
});
export const LONG_THEN_SHORT: Trade[] = [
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
    position_id: null,
    tag: null,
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
    position_id: null,
    tag: null,
    r: null,
  },
];

export const ORDERS = {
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
export const echo = (timeframe: string | ((width: number) => string) = "H1") => ({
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
export const held = (r: { status: number; body?: unknown }) => {
  let release = () => {};
  const gate = new Promise((done) => {
    release = () => done(null);
  });
  return { reply: { ...r, gate }, release: () => release() };
};
export const DAY = 86400;

// A reply waits for its `gate` when it has one; a function `body` answers the query it gets.
export type Reply =
  | { status: number; body?: unknown; gate?: Promise<unknown> }
  | "no answer"
  | "pending";
export let replies: Record<string, Reply[]>;
export let calls: string[];
export let chartQueries: URLSearchParams[];
// The tabs' paged table requests, in order.
export let pages: URL[];

// Chart loads asked and not yet answered; a held reply counts until it is released.
let inFlight = 0;
const DEBOUNCE_MS = 200;

/** Waits until the run viewer is quiet: no chart load in flight and no change for longer than the
 * 200 ms debounce, so no load is still to come (B6-one-paint spec 7.2). Throws when a held reply
 * keeps it busy. */
export async function quiet(): Promise<void> {
  const start = Date.now();
  let seen = -1;
  let since = start;
  while (Date.now() - start < 5000) {
    if (inFlight > 0 || lw.log.length !== seen) {
      seen = lw.log.length;
      since = Date.now();
    } else if (Date.now() - since > DEBOUNCE_MS + 20) return;
    await act(async () => {
      await new Promise((r) => setTimeout(r, 10));
    });
  }
  throw new Error(`the run viewer is not quiet: ${inFlight} chart load(s) in flight`);
}

export function reply(endpoint: string): Reply {
  const queue = replies[endpoint] ?? [];
  return (queue.length > 1 ? queue.shift() : queue[0]) ?? { status: 500 };
}

// Resets the recorder and the replies before each test of the file that calls it.
export function registerRunViewerHooks() {
  beforeEach(() => {
    calls = [];
    chartQueries = [];
    pages = [];
    inFlight = 0;
    lw.log = [];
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
        const isChart = endpoint === "chart";
        if (isChart) {
          chartQueries.push(url.searchParams);
          const [from, to] = ["from", "to"].map((k) => Number(url.searchParams.get(k)));
          lw.log.push({ kind: "load", from: from as number, to: to as number });
        }
        const r = reply(endpoint);
        if (r === "no answer") throw new TypeError("Failed to fetch");
        // A load that never answers is not in flight for `quiet`: nothing will come of it.
        if (r === "pending") return new Promise<Response>(() => {});
        if (isChart) inFlight += 1;
        try {
          await r.gate;
        } finally {
          if (isChart) inFlight -= 1;
        }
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
}

export function open(runId = RUN_ID) {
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

export const TITLE = "sample_ma_cross v1 · EURUSD · eurusd_h1";
export const chartApi = () => vi.mocked(createChart).mock.results[0]?.value;
// A range change counts as the user's only after an input that came after the chart's own last
// change (plan 1.4): a wheel, then the library's logical-range change.
export const emit = async (from: number, to: number) => {
  fireEvent.wheel(screen.getByTestId("run-chart"));
  await act(async () => lw.onRange?.({ from, to }));
};

// A drag on the price axis that leaves the scale manual over `from`–`to`, as the library does.
export const dragPrice = (from: number, to: number) => {
  fireEvent.pointerDown(screen.getByTestId("run-chart"));
  lw.autoScale = false;
  lw.priceRange = { from, to };
  fireEvent.mouseMove(document);
  fireEvent.pointerUp(document);
};
export const scaleText = () => screen.getByTestId("chart-scale").textContent;
