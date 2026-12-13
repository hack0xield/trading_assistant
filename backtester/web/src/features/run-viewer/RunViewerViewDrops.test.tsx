import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { lw } from "./chartRecorder";
import {
  CHART,
  chartQueries,
  echo,
  emit,
  held,
  LONG_THEN_SHORT,
  open,
  quiet,
  registerRunViewerHooks,
  replies,
  T0,
} from "./runViewerHarness";

vi.mock("lightweight-charts", () => import("./chartRecorder").then((m) => m.chartLibrary()));
registerRunViewerHooks();

const H = 3600;
// `emit(0, 40)` on the two H1 bars from T0 shows 40 hours from T0.
const CENTRE = T0 + 20 * H;
const span = (half: number) => ({ from: CENTRE - half * H, to: CENTRE + half * H });
// The load of a view: the view and one view width on each side (B2-run-viewer AC-27).
const load = (v: { from: number; to: number }) => {
  const w = v.to - v.from;
  return { kind: "load", from: Math.floor(v.from - w), to: Math.ceil(v.to + w) };
};
// The load the chart query `n` (0 the opening one) asked for.
const asked = (n: number) => ({
  kind: "load",
  from: Number(chartQueries[n]?.get("from")),
  to: Number(chartQueries[n]?.get("to")),
});
const M30 = { kind: "draw", first: T0, last: T0 + 1800, bars: 2 };
const place = (v: { from: number; to: number }) => ({ kind: "place", ...v });
const last = () => lw.visible.mock.calls.at(-1)?.[0];
const button = (name: string) => screen.getByRole("button", { name });
const row = (n: number) =>
  screen
    .getAllByRole("row")
    .find((r) => r.querySelector("td")?.textContent === String(n)) as HTMLElement;
/** Opens the run, shows 40 hours from T0 and waits until that view's own load is drawn. */
const zoomedIn = async () => {
  replies.trades = [{ status: 200, body: { trades: LONG_THEN_SHORT } }];
  open();
  const el = await screen.findByTestId("run-chart");
  await waitFor(() => expect(el.dataset.bars).toBe("2"));
  await waitFor(() => expect(button("Previous trade")).toBeEnabled());
  await emit(0, 40);
  await quiet();
};

describe("run viewer − and + dropped by a pan, a jump or a row (B6-one-paint AC-8, AC-13)", () => {
  it("AC-8, AC-12, AC-13: a pan inside the drawn bars while − waits drops it: nothing more loads and its answer is never drawn", async () => {
    const minus = held(echo("M5"));
    replies.chart = [echo(), echo(), minus.reply, echo()];
    await zoomedIn();
    const mark = lw.log.length;
    await userEvent.click(button("Zoom out"));
    await waitFor(() => expect(chartQueries).toHaveLength(3));
    await emit(0.5, 1.5);
    minus.release();
    await quiet();
    expect(lw.log.slice(mark)).toEqual([load(span(40))]);
    expect(chartQueries).toHaveLength(3);
    expect(screen.getByText("EURUSD · H1")).toBeInTheDocument();
  });

  it("AC-8, AC-13: ‹ while + waits drops it: the jump lands once on its own answer, and the answer of + is never drawn", async () => {
    const plus = held(echo("M5"));
    replies.chart = [echo(), echo(), plus.reply, echo("M30")];
    await zoomedIn();
    const mark = lw.log.length;
    await userEvent.click(button("Zoom in"));
    await waitFor(() => expect(chartQueries).toHaveLength(3));
    await userEvent.click(button("Previous trade"));
    await waitFor(() => expect(screen.getByText("EURUSD · M30")).toBeInTheDocument());
    plus.release();
    await quiet();
    expect(lw.log.slice(mark)).toEqual([
      load(span(10)),
      asked(3),
      M30,
      place(last()),
      { kind: "autoscale", on: true },
    ]);
    expect(chartQueries).toHaveLength(4);
    expect(screen.getByText("EURUSD · M30")).toBeInTheDocument();
  });

  it("AC-8, AC-13: a trade row while − waits drops it: the jump lands once on its own answer, and the answer of − is never drawn", async () => {
    const minus = held(echo("M5"));
    replies.chart = [echo(), echo(), minus.reply, echo("M30")];
    await zoomedIn();
    const mark = lw.log.length;
    await userEvent.click(button("Zoom out"));
    await waitFor(() => expect(chartQueries).toHaveLength(3));
    await userEvent.click(row(1));
    await waitFor(() => expect(screen.getByText("EURUSD · M30")).toBeInTheDocument());
    minus.release();
    await quiet();
    expect(lw.log.slice(mark)).toEqual([
      load(span(40)),
      asked(3),
      M30,
      place(last()),
      { kind: "autoscale", on: true },
    ]);
    expect(chartQueries).toHaveLength(4);
    expect(screen.getByText("EURUSD · M30")).toBeInTheDocument();
  });
});

describe("run viewer drops on a drawn answer with no bars (B6-one-paint AC-12, B2-run-viewer 6.16)", () => {
  it("AC-12, AC-13: a pan on drawn bars with none while › waits drops it and its step: its answer is never drawn and nothing loads", async () => {
    const jump = held(echo("M5"));
    const none = {
      status: 200,
      body: (q: URLSearchParams) => ({
        ...CHART,
        from: Number(q.get("from")),
        to: Number(q.get("to")),
        bars: { ...CHART.bars, time: [], open: [], high: [], low: [], close: [] },
      }),
    };
    replies.trades = [{ status: 200, body: { trades: LONG_THEN_SHORT } }];
    replies.chart = [echo(), none, jump.reply, echo()];
    open();
    const el = await screen.findByTestId("run-chart");
    await waitFor(() => expect(el.dataset.bars).toBe("2"));
    // A pan before the run's first bar draws an answer with no bars.
    await emit(-5000, -4999);
    await waitFor(() => expect(el.dataset.bars).toBe("0"));
    await quiet();
    const mark = lw.log.length;
    await userEvent.click(button("Next trade"));
    await waitFor(() => expect(chartQueries).toHaveLength(3));
    await emit(0.2, 1.2);
    jump.release();
    await quiet();
    expect(lw.log.slice(mark)).toEqual([asked(2)]);
    expect(chartQueries).toHaveLength(3);
    expect(screen.queryByTestId("chart-trade")).toBeNull();
  });
});
