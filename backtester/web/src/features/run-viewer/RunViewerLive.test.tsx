import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, render, screen, waitFor, within } from "@testing-library/react";
import { createMemoryRouter, RouterProvider } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Run, Strategies } from "@/api/queries";
import { I18nProvider } from "@/lib/i18n";
import { routes } from "@/routes";
import {
  CHART,
  calls,
  chartApi,
  END,
  echo,
  emit,
  open,
  quiet,
  RUN,
  RUN_ID,
  registerRunViewerHooks,
  replies,
  T0,
} from "./runViewerHarness";

vi.mock("lightweight-charts", () => import("./chartRecorder").then((m) => m.chartLibrary()));
registerRunViewerHooks();

class FakeSource {
  static all: FakeSource[] = [];
  onmessage: ((e: MessageEvent<string>) => void) | null = null;
  onerror: (() => void) | null = null;
  closed = false;
  constructor(readonly url: string) {
    FakeSource.all.push(this);
  }
  addEventListener() {}
  close() {
    this.closed = true;
  }
  send(over: Record<string, unknown> = {}) {
    const data = {
      status: "running",
      error: null,
      position: null,
      terminal_off_since: null,
      end_utc: "2026-12-14T10:00:00Z",
      counts: { trades: 0, orders: 0, signals: 0, log: { info: 0, warning: 0, error: 0 } },
      ...over,
    };
    this.onmessage?.({ data: JSON.stringify(data) } as MessageEvent<string>);
  }
}

const liveRun = (mode: "live" | "signal" = "live", over: Partial<Run> = {}): Run => ({
  ...RUN,
  ...over,
  record: {
    ...RUN.record,
    mode,
    status: "running",
    live: {
      warmup_from: "2026-12-01",
      started_utc: "2026-12-14T08:00:00Z",
      ended_utc: null,
      ended: null,
      error: null,
      magic: 1,
    },
    ...(over.record ?? {}),
  },
});
const POSITION = {
  side: "long" as const,
  volume: 0.5,
  price: 1.04123,
  floating_usd: 12.4,
  as_of: "2026-12-14T10:00:00Z",
};
const status = () => screen.getByTestId("run-status");
const runCalls = () => calls.filter((c) => c === "run").length;
const iso = (seconds: number) => new Date(seconds * 1000).toISOString().replace(".000", "");
const source = () => FakeSource.all.filter((s) => !s.closed)[0] as FakeSource;

beforeEach(() => {
  FakeSource.all = [];
  vi.stubGlobal("EventSource", FakeSource);
  vi.setSystemTime(new Date("2026-12-14T15:00:00Z"));
});
afterEach(() => vi.useRealTimers());

describe("live run header", () => {
  it("AC-9, AC-10: the title, meta line and `● Live · updated` of a live run", async () => {
    replies.run = [{ status: 200, body: liveRun() }];
    open();
    await screen.findByText("● Live");
    expect(status()).toHaveTextContent(/^● Live · updated \d\d:\d\d:\d\d$/);
    expect(within(status()).getByRole("status")).toHaveTextContent("● Live");
    expect(screen.getByText("Live · H1")).toBeInTheDocument();
    expect(screen.getByText("Started 2026-12-14 03:00 -05:00")).toBeInTheDocument();
    expect(screen.queryByText(/server –/)).toBeNull();
  });

  it("AC-10: a signal run reads `● Signal`", async () => {
    replies.run = [{ status: 200, body: liveRun("signal") }];
    open();
    expect(await screen.findByText("● Signal")).toBeInTheDocument();
    expect(screen.getByText("Signal · H1")).toBeInTheDocument();
  });

  it("AC-8: a backtest or a stopped run opens no stream and asks for nothing more", async () => {
    open();
    await screen.findByText("✓ Completed");
    await waitFor(() => expect(calls.length).toBeGreaterThan(0));
    const before = calls.length;
    await act(async () => {
      window.dispatchEvent(new Event("focus"));
      document.dispatchEvent(new Event("visibilitychange"));
    });
    expect(FakeSource.all).toHaveLength(0);
    expect(calls).toHaveLength(before);
  });

  it("AC-8: a running run opens exactly one stream and does not reload on focus", async () => {
    replies.run = [{ status: 200, body: liveRun() }];
    open();
    await screen.findByText("● Live");
    expect(FakeSource.all).toHaveLength(1);
    const before = calls.length;
    await act(async () => {
      window.dispatchEvent(new Event("focus"));
      document.dispatchEvent(new Event("visibilitychange"));
    });
    expect(calls).toHaveLength(before);
  });

  it("AC-8: a stopped run asks for nothing, the strategy list included, when its window shows again", async () => {
    vi.useRealTimers(); // `quiet` measures time with `Date.now()`
    replies.run = [
      { status: 200, body: { ...RUN, record: { ...liveRun().record, status: "stopped" } } },
    ];
    open();
    await screen.findByText("■ Stopped");
    await quiet();
    expect(calls).toContain("strategies");
    const before = calls.length;
    // TanStack Query listens for `visibilitychange` on `window`, not `document`.
    await act(async () => {
      window.dispatchEvent(new Event("visibilitychange"));
      window.dispatchEvent(new Event("online"));
    });
    await quiet();
    expect(FakeSource.all).toHaveLength(0);
    expect(calls).toHaveLength(before);
  });

  it("AC-8: a run opened with an older strategy list cached shows the current tier and run count", async () => {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const list = (runs: number, tier: string): Strategies => ({
      types: [
        {
          type: "sample_ma_cross",
          version: 1,
          runs,
          strategies: [{ name: "eurusd_h1", config: null, runs, tier, saved: null }],
        },
      ],
    });
    client.setQueryData(["strategies"], list(3, "rare"));
    replies.strategies = [{ status: 200, body: list(5, "popular") }];
    render(
      <I18nProvider>
        <QueryClientProvider client={client}>
          <RouterProvider
            router={createMemoryRouter(routes, { initialEntries: [`/runs/${RUN_ID}`] })}
          />
        </QueryClientProvider>
      </I18nProvider>,
    );
    expect(await screen.findByText("popular · 5")).toBeInTheDocument();
    expect(screen.queryByText("rare · 3")).toBeNull();
    expect(calls).toContain("strategies");
  });

  it("AC-11, AC-12: `⚠ Reconnecting` on an error, then the live status and a reload", async () => {
    replies.run = [{ status: 200, body: liveRun() }];
    open();
    await screen.findByText("● Live");
    act(() => source().send());
    // The first message reloads the run once (AC-1); the reopen reloads it again.
    await waitFor(() => expect(runCalls()).toBe(2));
    const before = runCalls();
    act(() => source().onerror?.());
    expect(await screen.findByText("⚠ Reconnecting")).toBeInTheDocument();
    await waitFor(() => expect(FakeSource.all.filter((s) => !s.closed)).toHaveLength(1), {
      timeout: 5000,
    });
    act(() => source().send());
    expect(await screen.findByText("● Live")).toBeInTheDocument();
    await waitFor(() => expect(runCalls()).toBe(before + 1));
  });

  it("AC-13: `⚠ Terminal off · since <HH:MM>` with the local time of the row", async () => {
    replies.run = [{ status: 200, body: liveRun() }];
    open();
    await screen.findByText("● Live");
    act(() => source().send({ terminal_off_since: "2026-12-14T10:05:00Z" }));
    expect(await screen.findByText("⚠ Terminal off · since 05:05")).toBeInTheDocument();
  });

  it("AC-14: a run that ends shows `■ Stopped` with no reload and no Follow latest", async () => {
    vi.useRealTimers(); // `quiet` measures time with `Date.now()`
    replies.run = [{ status: 200, body: liveRun() }];
    replies.chart = [echo()];
    open();
    await screen.findByText("● Live");
    await quiet();
    act(() => source().send({ end_utc: iso(END) }));
    await quiet();
    await emit(-3, 5);
    await quiet();
    const follow = () => screen.queryByRole("button", { name: "Follow latest" });
    expect(await screen.findByRole("button", { name: "Follow latest" })).toBeInTheDocument();
    const stopped = liveRun();
    stopped.record.status = "stopped";
    replies.run = [{ status: 200, body: stopped }];
    act(() => source().send({ status: "stopped", end_utc: iso(END) }));
    expect(await screen.findByText("■ Stopped")).toBeInTheDocument();
    expect(screen.queryByText(/updated/)).toBeNull();
    await waitFor(() => expect(follow()).toBeNull());
    await waitFor(() => expect(FakeSource.all.every((s) => s.closed)).toBe(true));
  });

  it("AC-20: a live run's Equity and Drawdown panes and legend rows show its stored balance curve", async () => {
    replies.run = [{ status: 200, body: liveRun() }];
    replies.equity = [
      {
        status: 200,
        body: { time: [T0, T0 + 3600], balance: [100000, 100010], drawdown_usd: [0, 5] },
      },
    ];
    open();
    const el = await screen.findByTestId("run-chart");
    await waitFor(() => expect(el.dataset.equity).toBe(String(CHART.bars.time.length)));
    type Drawn = { options: { title?: string }; setData: { mock: { calls: unknown[][] } } };
    const drawn = (chartApi().addSeries.mock.results as { value: Drawn }[]).map((r) => r.value);
    const values = (title: string) => {
      const data = drawn.find((x) => x.options.title === title)?.setData.mock.calls.at(-1)?.[0];
      return ((data ?? []) as { value: number }[]).map((p) => p.value);
    };
    expect(values("Equity, USD")).toEqual([100000, 100010]);
    expect(values("Drawdown, USD")).toEqual([-0, -5]);
    expect(screen.getByRole("checkbox", { name: "Equity" })).toBeChecked();
    expect(screen.getByRole("checkbox", { name: "Drawdown" })).toBeChecked();
  });

  it("AC-15: a failed run shows the error strip above the chart", async () => {
    const failed = liveRun();
    failed.record.status = "failed";
    if (failed.record.live) failed.record.live.error = "terminal refused the order";
    replies.run = [{ status: 200, body: failed }];
    open();
    expect(await screen.findByText("✕ Failed: terminal refused the order")).toBeInTheDocument();
    expect(screen.getByTestId("run-status")).toHaveTextContent("✕ Failed");
    expect(FakeSource.all).toHaveLength(0);
  });

  it("AC-18, AC-19: Open P&L, trades and Running for in the key stats", async () => {
    replies.run = [
      {
        status: 200,
        body: { ...liveRun(), position: POSITION, metrics: { ...RUN.metrics, trades: 3 } },
      },
    ];
    open();
    const row = within(await screen.findByTestId("stats-row"));
    expect(row.getByText("Net P&L, closed trades")).toBeInTheDocument();
    expect(row.getByText("+12.40")).toHaveClass("text-profit");
    expect(row.getByText(/▲ Long 0.5 at 1.04123/)).toBeInTheDocument();
    expect(row.getByText("3 closed · 1 open")).toBeInTheDocument();
    expect(row.getByText("7 h 00 m")).toBeInTheDocument();
  });

  it("AC-25: the status and strip read in Russian", async () => {
    localStorage.setItem("bt.lang", "ru");
    replies.run = [{ status: 200, body: liveRun() }];
    open();
    expect(await screen.findByText("● Живой")).toBeInTheDocument();
    act(() => source().onerror?.());
    expect(await screen.findByText("⚠ Переподключение")).toBeInTheDocument();
  });
});

// Each request's status as the server answers it: a chart range that is not two whole seconds with
// `from` before `to` answers 422 `bad range`, as `GET …/chart` does (live-start AC-16, plan 1.8 (d)).
let statuses: { path: string; status: number; query: string }[] = [];
beforeEach(() => {
  statuses = [];
  const inner = globalThis.fetch;
  vi.stubGlobal(
    "fetch",
    vi.fn(async (request: Request) => {
      const url = new URL(request.url);
      const range = ["from", "to"].map((k) => url.searchParams.get(k));
      const [from, to] = range.map(Number) as [number, number];
      const bad =
        url.pathname.endsWith("/chart") &&
        (range.some((v) => v === null || !/^-?\d+$/.test(v)) || from >= to);
      const res = bad
        ? Response.json({ detail: `bad range: ${from}–${to}` }, { status: 422 })
        : await inner(request);
      statuses.push({ path: url.pathname, status: res.status, query: url.search });
      return res;
    }),
  );
});

const MINUTE = 60;
/** A running M1 live run started at `start` (with milliseconds, as the runner stamps it) whose
 * stored bars run `first`..`last` (open times); its period ends at the later of the last bar's
 * close and the start, as `_stamp` writes it. */
const m1Run = (start: number, first: number, last: number): Run => {
  const run = liveRun();
  const end = Math.max(last + MINUTE, start);
  run.record = {
    ...run.record,
    timeframe: "M1",
    timeframes: null,
    period: { from: "2026-12-14", to: "2026-12-14", start_utc: isoMs(start), end_utc: isoMs(end) },
    bars: {
      count: (last - first) / MINUTE + 1,
      first_utc: iso(first),
      last_utc: iso(last),
      sha256: "c".repeat(64),
    },
  };
  if (run.record.live) run.record.live.started_utc = isoMs(start);
  return run;
};
const isoMs = (seconds: number) => new Date(seconds * 1000).toISOString();
/** The chart answer the server gives for `[from, to)` of M1 bars `first`..`last`. */
const m1Chart = (first: number, last: () => number) => ({
  status: 200,
  body: (q: URLSearchParams) => {
    const from = Number(q.get("from"));
    const to = Number(q.get("to"));
    const time: number[] = [];
    for (
      let t = Math.max(first, Math.ceil(from / MINUTE) * MINUTE);
      t < to && t <= last();
      t += MINUTE
    )
      time.push(t);
    const one = time.map(() => 1.04);
    return {
      timeframe: "M1",
      from,
      to,
      bars: { time, open: one, high: one, low: one, close: one },
      elements: [],
    };
  },
});

describe("live-start AC-16: every request of an update answers 2xx", () => {
  // Started 08:00:27.345; each update closes one more M1 bar after the start.
  const START_S = Date.parse("2026-12-14T08:00:27.345Z") / 1000;
  const BAR0 = Date.parse("2026-12-14T08:00:00Z") / 1000;

  async function updates(first: number, lastAtOpen: number) {
    vi.useRealTimers(); // `quiet` measures time with `Date.now()`
    let last = lastAtOpen;
    replies.run = [{ status: 200, body: m1Run(START_S, first, last) }];
    replies.chart = [m1Chart(first, () => last)];
    open();
    await screen.findByText("● Live");
    await quiet();
    for (let k = 1; k <= 2; k++) {
      last = BAR0 + k * MINUTE;
      replies.run = [{ status: 200, body: m1Run(START_S, first, last) }];
      act(() => source().send({ end_utc: iso(last + MINUTE) }));
      await quiet();
    }
    expect(statuses.filter((s) => s.path.endsWith("/chart")).length).toBeGreaterThan(1);
    expect(statuses.filter((s) => s.status >= 300)).toEqual([]);
  }

  it("live-start AC-16: a running run whose stored bars begin before its start", async () => {
    // 25 hours of warm-up bars stored before the start, the last closing at the start's minute.
    await updates(BAR0 - 25 * 3600, BAR0 - MINUTE);
  });

  it("live-start AC-16: a running run whose bars begin after its start", async () => {
    await updates(BAR0 + MINUTE, BAR0 + MINUTE);
  });
});
