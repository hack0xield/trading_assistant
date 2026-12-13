import { act, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { lw } from "./chartRecorder";
import {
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
// The load of a view: the view and one view width on each side (B2-run-viewer AC-27).
const load = (v: { from: number; to: number }) => {
  const w = v.to - v.from;
  return { kind: "load", from: Math.floor(v.from - w), to: Math.ceil(v.to + w) };
};
const DRAW = { kind: "draw", first: T0, last: T0 + H, bars: 2 };
const place = (v: { from: number; to: number }) => ({ kind: "place", ...v });
const button = (name: string) => screen.getByRole("button", { name });
// The load the chart query `n` (0 the opening one) asked for.
const asked = (n: number) => ({
  kind: "load",
  from: Number(chartQueries[n]?.get("from")),
  to: Number(chartQueries[n]?.get("to")),
});
const row = (n: number) =>
  screen
    .getAllByRole("row")
    .find((r) => r.querySelector("td")?.textContent === String(n)) as HTMLElement;
// A click on the bar of trade 1, the long at T0, which selects it (B6-table-navigation AC-14).
const clickTrade1 = () => act(async () => lw.onClick?.({ time: T0, point: { x: 10, y: 10 } }));
const opened = async () => {
  replies.trades = [{ status: 200, body: { trades: LONG_THEN_SHORT } }];
  open();
  const el = await screen.findByTestId("run-chart");
  await waitFor(() => expect(el.dataset.bars).toBe("2"));
  await waitFor(() => expect(button("Previous trade")).toBeEnabled());
};
/** Presses ‹ and waits until its jump asks for its load. */
const stepBack = async () => {
  const asked = chartQueries.length;
  await userEvent.click(button("Previous trade"));
  await waitFor(() => expect(chartQueries).toHaveLength(asked + 1));
};

describe("run viewer dropped jumps and view changes (B6-one-paint)", () => {
  it("AC-12, AC-13, 6.8: a zoom, ‹ within 200 ms, then a bar click on a trade loads the zoomed view, and the jump's answer is never drawn", async () => {
    const jump = held(echo());
    replies.chart = [echo(), jump.reply, echo()];
    await opened();
    const mark = lw.log.length;
    await emit(0, 40);
    await stepBack();
    await clickTrade1();
    jump.release();
    await quiet();
    const view = { from: T0, to: T0 + 40 * H };
    expect(lw.log[mark]?.kind).toBe("load");
    expect(lw.log.slice(mark + 1)).toEqual([load(view), DRAW, place(view)]);
  });

  it("AC-12, AC-13: a pan inside the drawn bars with no zoom drops a waiting jump and loads nothing; its answer is never drawn", async () => {
    const jump = held(echo());
    replies.chart = [echo(), jump.reply, echo()];
    await opened();
    const mark = lw.log.length;
    await stepBack();
    await emit(0.5, 1.5);
    jump.release();
    await quiet();
    expect(lw.log.slice(mark).map((e) => e.kind)).toEqual(["load"]);
    expect(chartQueries).toHaveLength(2);
  });

  it("AC-12, 6.7: a pan out of the drawn bars while a jump waits loads the panned view, and the jump's answer is never drawn", async () => {
    const jump = held(echo());
    replies.chart = [echo(), jump.reply, echo()];
    await opened();
    const mark = lw.log.length;
    await stepBack();
    await emit(-5000, -4999);
    jump.release();
    await quiet();
    const panned = { from: T0 - 5000 * H, to: T0 - 4999 * H };
    expect(lw.log[mark]?.kind).toBe("load");
    expect(lw.log.slice(mark + 1)).toEqual([load(panned), DRAW, place(panned)]);
  });

  it("AC-12, AC-13: a bar click on a trade while + waits drops it; the zoom since the drawn bars loads the view", async () => {
    const plus = held(echo());
    replies.chart = [echo(), plus.reply, echo()];
    await opened();
    const mark = lw.log.length;
    await emit(0, 40);
    await userEvent.click(button("Zoom in"));
    await waitFor(() => expect(chartQueries).toHaveLength(2));
    await clickTrade1();
    plus.release();
    await quiet();
    const view = { from: T0, to: T0 + 40 * H };
    expect(lw.log.slice(mark)).toEqual([
      load({ from: T0 + 10 * H, to: T0 + 30 * H }),
      load(view),
      DRAW,
      place(view),
    ]);
  });

  it("AC-12, AC-13, D-3: ‹ then › back to the placed trade before the first answer: that answer is never drawn and nothing loads", async () => {
    const back = held(echo("M5"));
    replies.chart = [echo(), echo("M30"), back.reply, echo()];
    await opened();
    // From the whole period's centre, ‹ goes to trade 2 and lands on its answer.
    await stepBack();
    await waitFor(() => expect(screen.getByText("EURUSD · M30")).toBeInTheDocument());
    await quiet();
    const mark = lw.log.length;
    await stepBack();
    expect(screen.getByTestId("chart-trade")).toHaveTextContent("#1 of 2");
    await userEvent.click(button("Next trade"));
    expect(screen.getByTestId("chart-trade")).toHaveTextContent("#2 of 2");
    back.release();
    await quiet();
    expect(lw.log.slice(mark)).toEqual([asked(2)]);
    expect(chartQueries).toHaveLength(3);
    expect(screen.getByText("EURUSD · M30")).toBeInTheDocument();
  });

  it("AC-12, AC-13, D-3: row 2 then row 1, whose answer is drawn, before row 2's answer: row 1 lands at once and row 2's answer is never drawn", async () => {
    const two = held(echo("M5"));
    replies.chart = [echo(), echo("M30"), two.reply, echo()];
    await opened();
    await userEvent.click(row(1));
    await waitFor(() => expect(screen.getByText("EURUSD · M30")).toBeInTheDocument());
    await quiet();
    const view = lw.visible.mock.calls.at(-1)?.[0];
    // A pan inside the drawn bars with no zoom ends the placed jump and loads nothing.
    await emit(0.2, 1.2);
    await quiet();
    const mark = lw.log.length;
    await userEvent.click(row(2));
    await waitFor(() => expect(chartQueries).toHaveLength(3));
    await userEvent.click(row(1));
    two.release();
    await quiet();
    expect(lw.log.slice(mark)).toEqual([asked(2), place(view), { kind: "autoscale", on: true }]);
    expect(chartQueries).toHaveLength(3);
    expect(screen.getByText("EURUSD · M30")).toBeInTheDocument();
  });

  it("AC-14: a pan that drops a jump whose load failed removes the error strip and its Retry", async () => {
    replies.chart = [echo(), { status: 500 }, echo()];
    await opened();
    const mark = lw.log.length;
    await userEvent.click(button("Previous trade"));
    expect(await screen.findByText("Could not load chart: 500")).toBeInTheDocument();
    await emit(0.5, 1.5);
    await waitFor(() => expect(screen.queryByRole("alert")).toBeNull());
    expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
    await quiet();
    expect(lw.log.slice(mark).map((e) => e.kind)).toEqual(["load"]);
  });
});
