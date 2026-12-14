import { act, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { Run } from "@/api/queries";
import { lw } from "./chartRecorder";
import {
  chartQueries,
  END,
  echo,
  emit,
  held,
  open,
  quiet,
  RUN,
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
  constructor(readonly url: string) {
    FakeSource.all.push(this);
  }
  addEventListener() {}
  close() {}
  send(end: number, over: Record<string, unknown> = {}) {
    const data = {
      status: "running",
      error: null,
      position: null,
      terminal_off_since: null,
      end_utc: new Date(end * 1000).toISOString().replace(".000", ""),
      counts: { trades: 0, orders: 0, signals: 0, log: { info: 0, warning: 0, error: 0 } },
      ...over,
    };
    this.onmessage?.({ data: JSON.stringify(data) } as MessageEvent<string>);
  }
}

const liveRun = (): Run => ({
  ...RUN,
  record: {
    ...RUN.record,
    mode: "live",
    status: "running",
    live: {
      warmup_from: "2025-02-01",
      started_utc: "2025-02-28T22:00:00Z",
      ended_utc: null,
      ended: null,
      error: null,
      magic: 1,
    },
  },
});
const source = () => FakeSource.all[0] as FakeSource;
const follow = () => screen.queryByRole("button", { name: "Follow latest" });
const places = () => lw.log.filter((e) => e.kind === "place");
const HOUR = 3600;

async function opened() {
  replies.run = [{ status: 200, body: liveRun() }];
  replies.chart = [echo()];
  open();
  await screen.findByText("● Live");
  await quiet();
  act(() => source().send(END));
}

beforeEach(() => {
  FakeSource.all = [];
  vi.stubGlobal("EventSource", FakeSource);
});

describe("chart updates of a running run", () => {
  it("AC-1, AC-5: a following view moves to the new end at the same span and lands in one paint", async () => {
    await opened();
    expect(follow()).toBeNull();
    const span = END - Date.parse("2025-02-28T22:00:00Z") / 1000;
    lw.log = [];
    act(() => source().send(END + HOUR));
    await waitFor(() => expect(places().length).toBeGreaterThan(0));
    await quiet();
    const kinds = lw.log.map((e) => e.kind);
    // One load, one draw, then the view: nothing is painted between the new bars and their view.
    expect(kinds.filter((k) => k === "load")).toHaveLength(2);
    expect(kinds.filter((k) => k === "draw")).toHaveLength(1);
    expect(kinds.indexOf("draw")).toBeLessThan(kinds.indexOf("place"));
    const view = places().at(-1);
    expect(view).toMatchObject({ to: END + HOUR });
    expect((view as { from: number; to: number }).to - (view as { from: number }).from).toBe(span);
    expect(follow()).toBeNull();
  });

  it("AC-6: a view off the newest bar keeps its range, shows Follow latest, and the button follows", async () => {
    await opened();
    await emit(-3, 5);
    await quiet();
    const view = places().at(-1) ?? null;
    expect(await screen.findByRole("button", { name: "Follow latest" })).toBeInTheDocument();
    const before = chartQueries.length;
    const placed = places().length;
    act(() => source().send(END + HOUR));
    await waitFor(() => expect(chartQueries.length).toBeGreaterThan(before));
    await quiet();
    // The loaded range is asked again; the view stays where the admin left it.
    const key = (q: URLSearchParams) => `${q.get("from")}-${q.get("to")}`;
    const earlier = new Set(chartQueries.slice(0, before).map(key));
    expect(chartQueries.slice(before).some((q) => earlier.has(key(q)))).toBe(true);
    expect(
      places()
        .slice(placed)
        .every((p) => p.from === view?.from && p.to === view?.to),
    ).toBe(true);
    expect(follow()).not.toBeNull();

    await userEvent.click(follow() as HTMLElement);
    await quiet();
    const now = places().at(-1) as { from: number; to: number };
    expect(now.to).toBe(END + HOUR);
    expect(now.to - now.from).toBe(8 * HOUR);
    expect(follow()).toBeNull();
  });

  it("AC-5: a stream message before the chart reports its first view keeps the opening view, newest bar in view, in one paint", async () => {
    replies.run = [{ status: 200, body: liveRun() }];
    // The answer to the opening range, held until the message is in, has bars of its own.
    const early = echo();
    const first = held({
      status: 200,
      body: (q: URLSearchParams) => {
        const chart = early.body(q);
        return { ...chart, bars: { ...chart.bars, time: [T0 - HOUR, T0] } };
      },
    });
    replies.chart = [first.reply, echo()];
    open();
    await screen.findByText("● Live");
    await waitFor(() => expect(chartQueries.length).toBeGreaterThan(0));
    expect(lw.log.some((e) => e.kind === "draw" || e.kind === "place")).toBe(false);
    // The first message of the connection reloads; the run has grown by a bar meanwhile.
    act(() => source().send(END + HOUR));
    first.release();
    await quiet();
    const start = Date.parse("2025-02-28T22:00:00Z") / 1000;
    const draws = lw.log.filter((e) => e.kind === "draw");
    // Only the grown range's answer is drawn, then the view: the held one is never painted.
    expect(draws).toEqual([{ kind: "draw", first: T0, last: T0 + HOUR, bars: 2 }]);
    const kinds = lw.log.map((e) => e.kind);
    expect(kinds.indexOf("draw")).toBeLessThan(kinds.indexOf("place"));
    // As a fresh open of the grown run places it: the whole period up to the newest bar.
    expect(places().length).toBeGreaterThan(0);
    for (const view of places()) expect(view).toMatchObject({ from: start, to: END + HOUR });
    expect(follow()).toBeNull();
  });

  it("AC-6: a backtest has no Follow latest and loads nothing on its own", async () => {
    open();
    await screen.findByText("✓ Completed");
    await quiet();
    expect(FakeSource.all).toHaveLength(0);
    expect(follow()).toBeNull();
  });
});
