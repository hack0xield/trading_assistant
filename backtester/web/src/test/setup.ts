import "@testing-library/jest-dom/vitest";
import { cleanup } from "@testing-library/react";
import { afterEach, vi } from "vitest";

afterEach(() => cleanup());

// jsdom has no canvas: the third-party chart library is replaced by a recorder (plan 1.15).
// The canvas itself is checked by Playwright on the built app (`e2e/`).
vi.mock("lightweight-charts", () => {
  const series = (type: string, options: unknown) => ({ type, options, setData: vi.fn() });
  return {
    CandlestickSeries: "Candlestick",
    LineSeries: "Line",
    createChart: vi.fn(() => ({
      addSeries: vi.fn(series),
      removeSeries: vi.fn(),
      timeScale: () => ({ fitContent: vi.fn() }),
      remove: vi.fn(),
    })),
    createSeriesMarkers: vi.fn(() => ({ setMarkers: vi.fn() })),
  };
});
