import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { Run } from "@/api/queries";
import { I18nProvider } from "@/lib/i18n";
import { RunDetails } from "./RunDetails";

const full = {
  record: {
    run_id: "01JFZ8M3QK7T2V9C4XWB6N5RDX",
    created_utc: "2026-12-10T16:42:00Z",
    strategy: { type: "margin_zone_e50", version: 2 },
    engine_version: "1.4",
    app_version: "0.9.0",
    broker_profile: { id: "metaquotes-demo", sha256: "x" },
    timeframe: "H4",
    timeframes: [
      { timeframe: "M1", count: 1234567 },
      { timeframe: "H4", count: 5120 },
    ],
    bars: { count: 1 },
    config: { fast: 10, nested: { a: 1 }, period: { from: "2024-01-01", to: "2024-12-31" } },
    config_sha256: "abc123",
    seed: 7,
    requester: "admin",
    data_snapshot: { id: "snap-1", months: [] },
    datasets: [{ name: "cme_margins", version: 3 }],
    fill_model: { same_bar: "pessimistic" },
    rerun_of: null,
  },
  metrics: {
    starting_balance: 100000,
    final_balance: 104872.6,
    commission_usd: -12,
    gross_profit_usd: 9000.5,
  },
  quality: {
    gaps: [{ start_utc: "2022-03-08T14:20:00Z", end_utc: "2022-03-08T16:25:00Z", minutes: 125 }],
    outliers: [{ time_utc: "x", reason: "y" }],
    missing_sessions: ["2022-12-26", "2022-12-27"],
    days: { open: 1, closed: 2, unknown: 0, after_calendar: 4 },
    trading_calendar: { profile: "cme", version: 5 },
  },
} as unknown as Run;

const show = (run: Run) =>
  render(
    <I18nProvider>
      <RunDetails run={run} zone="UTC" />
    </I18nProvider>,
  );

const value = (label: string) =>
  screen.getByText(label).closest("div")?.querySelector("dd")?.textContent;

// B2-run-panels AC-18
describe("RunDetails", () => {
  it("shows the four groups with their fields and a gap box", () => {
    show(full);
    for (const g of ["Run record", "Account and costs", "Data quality", "Parameters"]) {
      expect(screen.getByRole("heading", { name: g })).toBeTruthy();
    }
    expect(value("Strategy")).toBe("margin_zone_e50 v2");
    expect(value("Reference datasets")).toBe("cme_margins v3");
    expect(value("Same-bar rule")).toBe("pessimistic");
    expect(value("Created")).toBe("2026-12-10 16:42");
    expect(value("Final balance")).toBe("104,872.60 USD");
    expect(value("Bars, M1")).toBe("1,234,567");
    expect(value("Trading calendar")).toBe("cme v5");
    expect(value("Closed weekdays")).toBe("2");
    expect(value("Days after the calendar")).toBe("4");
    expect(value("nested")).toBe('{"a":1}');
    // fixes-2026-12-13 AC-12: the config's period is not the one the run ran on.
    const params = screen.getByRole("heading", { name: "Parameters" }).closest("section");
    expect(within(params as HTMLElement).getByText("fast")).toBeTruthy();
    expect(within(params as HTMLElement).queryByText("period")).toBeNull();
    expect(screen.queryByText(/2024-12-31/)).toBeNull();
    const box = screen.getByRole("region", { name: "Gaps" });
    expect(within(box).getByText("2022-03-08 14:20 → 2022-03-08 16:25 · 2 h 05 m")).toBeTruthy();
  });

  it("shows — for what an old run does not hold", () => {
    const old = {
      record: {
        ...full.record,
        timeframes: null,
        data_snapshot: null,
        datasets: null,
        fill_model: null,
        requester: null,
        bars: { count: 500 },
      },
      metrics: { starting_balance: 1, final_balance: 2 },
      quality: null,
    } as unknown as Run;
    show(old);
    for (const l of [
      "Data snapshot",
      "Reference datasets",
      "Same-bar rule",
      "Requester",
      "Rerun of",
      "Commission",
      "Gross loss",
      "Trading calendar",
      "Gaps",
      "Closed weekdays",
    ]) {
      expect(value(l)).toBe("—");
    }
    expect(value("Bars, H4")).toBe("500");
    expect(screen.queryByRole("region", { name: "Gaps" })).toBeNull();
  });
});
