import { act, screen, waitFor, within } from "@testing-library/react";
import { createChart } from "lightweight-charts";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Run } from "@/api/queries";
import { lw } from "./chartRecorder";
import { calls, NO_BAR_RUN, open, RUN, registerRunViewerHooks, replies } from "./runViewerHarness";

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
      end_utc: NO_BAR_RUN.record.period.end_utc,
      counts: { trades: 0, orders: 0, signals: 0, log: { info: 0, warning: 0, error: 0 } },
      ...over,
    };
    this.onmessage?.({ data: JSON.stringify(data) } as MessageEvent<string>);
  }
}
const source = () => FakeSource.all.filter((s) => !s.closed)[0] as FakeSource;

// Each request's status, so a test sees that the page asked nothing that failed.
let statuses: number[] = [];
beforeEach(() => {
  FakeSource.all = [];
  vi.stubGlobal("EventSource", FakeSource);
  vi.setSystemTime(new Date("2026-12-14T15:00:00Z"));
  statuses = [];
  const inner = globalThis.fetch;
  vi.stubGlobal(
    "fetch",
    vi.fn(async (request: Request) => {
      const res = await inner(request);
      statuses.push(res.status);
      return res;
    }),
  );
});
afterEach(() => vi.useRealTimers());

const ended = (status: "failed" | "stopped", error: string | null = null): Run => ({
  ...NO_BAR_RUN,
  record: {
    ...NO_BAR_RUN.record,
    status,
    instrument: { symbol: "EURUSD", digits: null, contract_size: null, currency_profit: null },
    live: NO_BAR_RUN.record.live && { ...NO_BAR_RUN.record.live, error },
  },
});
const empty = () => screen.getByTestId("chart-empty");

describe("a live run with no bar", () => {
  it("live-start AC-12: the chart area's Empty state, disabled controls, zero stats, empty tables", async () => {
    replies.run = [{ status: 200, body: NO_BAR_RUN }];
    open();
    expect(await screen.findByText("Waiting for the first bar")).toBeInTheDocument();
    expect(
      within(empty()).getByText("Bars appear when the first bar after the start closes."),
    ).toBeInTheDocument();
    const buttons = within(empty()).getAllByRole("button");
    expect(buttons.length).toBeGreaterThan(0);
    for (const b of buttons) expect(b).toBeDisabled();
    const row = within(screen.getByTestId("stats-row"));
    expect(row.getByText("Net P&L, closed trades").nextSibling).toHaveTextContent("0.00 USD");
    expect(row.getByText("0 closed")).toBeInTheDocument();
    expect(row.getByText("Win rate").nextSibling).toHaveTextContent("—");
    expect(row.getByText("Max drawdown").nextSibling).toHaveTextContent("0.00 USD");
    expect(row.getByText("Open P&L").nextSibling).toHaveTextContent("— Flat");
    expect(await screen.findByText("No trades in this run.")).toBeInTheDocument();
    expect(screen.queryByTestId("run-chart")).toBeNull();
    expect(calls).not.toContain("chart");
    expect(statuses.filter((s) => s >= 300)).toEqual([]);
  });

  it("live-start AC-13: the first bar's update shows the chart with no reload, in one paint", async () => {
    replies.run = [{ status: 200, body: NO_BAR_RUN }];
    open();
    await screen.findByText("Waiting for the first bar");
    act(() => source().send());
    await waitFor(() => expect(calls.filter((c) => c === "run")).toHaveLength(2));
    // What the chart area shows at each DOM change from the update on.
    const seen: string[] = [];
    const observer = new MutationObserver(() => {
      const now = screen.queryByTestId("chart-empty")
        ? "empty"
        : screen.queryByRole("status", { name: "Loading" })
          ? "skeleton"
          : screen.queryByTestId("run-chart")
            ? `chart:${lw.log.filter((e) => e.kind === "draw").length}`
            : "none";
      if (seen.at(-1) !== now) seen.push(now);
    });
    observer.observe(document.body, { childList: true, subtree: true, attributes: true });
    const bar = Date.parse("2026-12-14T08:01:00Z") / 1000;
    const first: Run = {
      ...NO_BAR_RUN,
      record: {
        ...NO_BAR_RUN.record,
        period: { ...NO_BAR_RUN.record.period, end_utc: "2026-12-14T08:02:00Z" },
        bars: {
          count: 1,
          first_utc: "2026-12-14T08:01:00Z",
          last_utc: "2026-12-14T08:01:00Z",
          sha256: "d".repeat(64),
        },
      },
    };
    replies.run = [{ status: 200, body: first }];
    replies.chart = [
      {
        status: 200,
        body: (q: URLSearchParams) => ({
          timeframe: "M1",
          from: Number(q.get("from")),
          to: Number(q.get("to")),
          bars: { time: [bar], open: [1.04], high: [1.041], low: [1.039], close: [1.04] },
          elements: [],
        }),
      },
    ];
    const at = Date.now();
    act(() => source().send({ end_utc: "2026-12-14T08:02:00Z" }));
    expect(await screen.findByTestId("run-chart")).toBeInTheDocument();
    expect(Date.now() - at).toBeLessThan(5000);
    observer.disconnect();
    expect(seen.filter((s) => s !== "empty")).toEqual(["chart:1"]);
    expect(screen.queryByTestId("chart-empty")).toBeNull();
    expect(vi.mocked(createChart)).toHaveBeenCalledTimes(1);
    expect(statuses.filter((s) => s >= 300)).toEqual([]);
  });

  it("live-start AC-14: a failed run with no bar shows the Empty state below the failed strip", async () => {
    replies.run = [{ status: 200, body: ended("failed", "broker profile refused") }];
    open();
    const title = await screen.findByText("No bars in this run");
    expect(screen.getByText("The run ended before its first bar closed.")).toBeInTheDocument();
    const strip = screen.getByTestId("failed-strip");
    expect(strip).toHaveTextContent("broker profile refused");
    expect(strip.compareDocumentPosition(title) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    for (const b of within(empty()).getAllByRole("button")) expect(b).toBeDisabled();
    expect(calls).not.toContain("chart");
  });

  it("live-start AC-14: a stopped run with no bar shows the same Empty state, no strip", async () => {
    replies.run = [{ status: 200, body: { ...ended("stopped"), chart: false } }];
    open();
    expect(await screen.findByText("No bars in this run")).toBeInTheDocument();
    expect(screen.queryByTestId("failed-strip")).toBeNull();
    expect(screen.queryByText(/stored before charts/)).toBeNull();
  });

  it("live-start AC-19: the Empty states read in Russian", async () => {
    localStorage.setItem("bt.lang", "ru");
    replies.run = [{ status: 200, body: NO_BAR_RUN }];
    open();
    expect(await screen.findByText("Ожидание первого бара")).toBeInTheDocument();
    expect(
      screen.getByText("Бары появятся, когда закроется первый бар после старта."),
    ).toBeInTheDocument();
    replies.run = [{ status: 200, body: ended("stopped") }];
    act(() => source().send({ status: "stopped" }));
    expect(await screen.findByText("В этом запуске нет баров")).toBeInTheDocument();
    expect(
      screen.getByText("Запуск завершился раньше, чем закрылся его первый бар."),
    ).toBeInTheDocument();
  });
});

// A backtest keeps its view: the Empty state is for live and signal runs only.
it("live-start AC-12: a backtest is never shown as waiting for a bar", async () => {
  open();
  await screen.findByText("✓ Completed");
  expect(screen.queryByTestId("chart-empty")).toBeNull();
  expect(RUN.record.mode ?? "backtest").toBe("backtest");
});
