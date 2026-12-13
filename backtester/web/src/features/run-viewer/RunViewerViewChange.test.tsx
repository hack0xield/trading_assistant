import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { I18nProvider } from "@/lib/i18n";
import { ChartHeader } from "./ChartHeader";
import { lw } from "./chartRecorder";
import {
  chartQueries,
  dragPrice,
  END,
  echo,
  emit,
  held,
  open,
  quiet,
  registerRunViewerHooks,
  replies,
  START,
  scaleText,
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
const DRAW = { kind: "draw", first: T0, last: T0 + H, bars: 2 };
const place = (v: { from: number; to: number }) => ({ kind: "place", ...v });
const last = () => lw.visible.mock.calls.at(-1)?.[0];
const button = (name: string) => screen.getByRole("button", { name });
const opened = async () => {
  open();
  const el = await screen.findByTestId("run-chart");
  await waitFor(() => expect(el.dataset.bars).toBe("2"));
  await waitFor(() => expect(lw.onRange).not.toBeNull());
};

describe("run viewer Whole run, − and + (B6-one-paint)", () => {
  it("AC-6, B2-run-viewer AC-86: − keeps the view, bars and manual price scale until its answer, then draws once and moves once", async () => {
    const minus = held(echo());
    replies.chart = [echo(), minus.reply, echo()];
    await opened();
    await emit(0, 40);
    dragPrice(1.04, 1.042);
    const price = lw.priceRange;
    const mark = lw.log.length;
    await userEvent.click(button("Zoom out"));
    await waitFor(() => expect(chartQueries).toHaveLength(2));
    await new Promise((r) => setTimeout(r, 50));
    expect(lw.log.slice(mark)).toEqual([load(span(40))]);
    expect(lw.priceRange).toEqual(price);
    minus.release();
    await quiet();
    expect(lw.log.slice(mark)).toEqual([load(span(40)), DRAW, place(span(40))]);
    expect(lw.autoScale).toBe(false);
    expect(scaleText()).toMatch(/Price 2\.0×$/);
    expect(chartQueries).toHaveLength(2);
  });

  it("AC-7, B2-run-viewer AC-85: Whole run from a close view lands at once on the opening answer, auto-scale on, with no request", async () => {
    replies.chart = [echo()];
    await opened();
    await emit(0, 40);
    // The view's own load replaces the opening answer drawn.
    await quiet();
    dragPrice(1.04, 1.042);
    const mark = lw.log.length;
    const asked = chartQueries.length;
    await userEvent.click(button("Whole run"));
    await quiet();
    expect(lw.log.slice(mark)).toEqual([
      DRAW,
      place({ from: START, to: END }),
      { kind: "autoscale", on: true },
    ]);
    expect(chartQueries).toHaveLength(asked);
    expect(scaleText()).toBe("Zoom 1.0× · Price auto");
  });

  it("AC-9, AC-8: two quick + presses show a quarter of the span; the first, dropped, is never drawn", async () => {
    const first = held(echo());
    replies.chart = [echo(), first.reply, echo()];
    await opened();
    await emit(0, 40);
    const mark = lw.log.length;
    await userEvent.click(button("Zoom in"));
    await userEvent.click(button("Zoom in"));
    await waitFor(() => expect(last()).toEqual(span(5)));
    first.release();
    await quiet();
    expect(lw.log.slice(mark)).toEqual([load(span(10)), load(span(5)), DRAW, place(span(5))]);
  });

  it("AC-8: a wheel zoom while + waits drops it: the zoomed view loads as a pan's does and the answer of + is never drawn", async () => {
    const plus = held(echo());
    replies.chart = [echo(), plus.reply, echo()];
    await opened();
    await emit(0, 40);
    await userEvent.click(button("Zoom in"));
    await waitFor(() => expect(chartQueries).toHaveLength(2));
    const mark = lw.log.length;
    await emit(0, 30);
    plus.release();
    await quiet();
    const zoomed = { from: T0, to: T0 + 30 * H };
    expect(lw.log.slice(mark)).toEqual([load(zoomed), DRAW, place(zoomed)]);
  });

  it("6.15: Auto while − waits only turns the price scale to auto; − still lands", async () => {
    const minus = held(echo());
    replies.chart = [echo(), minus.reply, echo()];
    await opened();
    await emit(0, 40);
    dragPrice(1.04, 1.042);
    await userEvent.click(button("Zoom out"));
    await waitFor(() => expect(chartQueries).toHaveLength(2));
    await userEvent.click(button("Auto price scale"));
    expect(lw.autoScale).toBe(true);
    minus.release();
    await waitFor(() => expect(last()).toEqual(span(40)));
    expect(lw.autoScale).toBe(true);
  });

  it("AC-10: a failed answer keeps − waiting, and Retry's answer lands it", async () => {
    replies.chart = [echo(), { status: 500 }, echo()];
    await opened();
    await emit(0, 40);
    const mark = lw.log.length;
    await userEvent.click(button("Zoom out"));
    expect(await screen.findByText("Could not load chart: 500")).toBeInTheDocument();
    expect(lw.log.slice(mark)).toEqual([load(span(40))]);
    await userEvent.click(button("Retry"));
    await waitFor(() => expect(last()).toEqual(span(40)));
    await quiet();
    expect(lw.log.slice(mark)).toEqual([load(span(40)), load(span(40)), DRAW, place(span(40))]);
  });

  it("AC-11, B2-run-viewer AC-85: Whole run on the whole period neither moves nor loads, but turns auto-scale on", async () => {
    replies.chart = [echo()];
    await opened();
    dragPrice(1.04, 1.042);
    const mark = lw.log.length;
    await userEvent.click(button("Whole run"));
    await quiet();
    expect(lw.log.slice(mark)).toEqual([{ kind: "autoscale", on: true }]);
    expect(chartQueries).toHaveLength(1);
    expect(scaleText()).toBe("Zoom 1.0× · Price auto");
  });

  it("6.6: + then − back lands at once on the earlier view's held answer", async () => {
    replies.chart = [echo()];
    await opened();
    await emit(0, 40);
    await quiet();
    await userEvent.click(button("Zoom in"));
    await waitFor(() => expect(last()).toEqual(span(10)));
    const mark = lw.log.length;
    const asked = chartQueries.length;
    await userEvent.click(button("Zoom out"));
    await quiet();
    expect(lw.log.slice(mark)).toEqual([DRAW, place({ from: T0, to: T0 + 40 * H })]);
    expect(chartQueries).toHaveLength(asked);
  });
});

describe("chart header while a view change waits (B6-one-paint AC-9, 6.16)", () => {
  it("+ while Whole run waits shows half the whole period, and − is disabled", async () => {
    const onView = vi.fn();
    render(
      <I18nProvider>
        <ChartHeader
          symbol="EURUSD"
          timeframe="H1"
          visible={[T0, T0 + 40 * H]}
          waiting={[START, END]}
          whole={[START, END]}
          zone="UTC"
          trades={[]}
          timeframes={["H1"]}
          stepped={null}
          onStep={vi.fn()}
          price={{ auto: true, factor: 1 }}
          onView={onView}
          onWhole={vi.fn()}
          onAuto={vi.fn()}
        />
      </I18nProvider>,
    );
    expect(button("Zoom out")).toBeDisabled();
    await userEvent.click(button("Zoom in"));
    const centre = (START + END) / 2;
    const quarter = (END - START) / 4;
    expect(onView).toHaveBeenCalledWith([centre - quarter, centre + quarter]);
  });
});
