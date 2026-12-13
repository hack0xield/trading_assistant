import { vi } from "vitest";
import { indexTime } from "@/chart/range";

// The chart library needs a canvas; this recorder keeps what the viewer asked of it (plan 1.15).
// `visible` gets each placed view as times: the chart places a logical range of its candles, read
// back here with the candles last set, as the library shows it. The right price scale keeps its
// mode and its manual range in `autoScale` and `priceRange`.
export const lw = {
  onRange: null as null | ((r: { from: number; to: number } | null) => void),
  onClick: null as null | ((p: { time?: number; point?: { x: number; y: number } }) => void),
  visible: vi.fn(),
  times: [] as number[],
  autoScale: true,
  priceRange: null as null | { from: number; to: number },
  axisWidth: 0,
};
// The mocked library; each test file mocks `lightweight-charts` with it:
// vi.mock("lightweight-charts", () => import("./chartRecorder").then((m) => m.chartLibrary()));
export function chartLibrary() {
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
}
