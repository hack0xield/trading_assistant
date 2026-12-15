import { render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router";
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

const show = (run: Run, narrow = false) =>
  render(
    <I18nProvider>
      <MemoryRouter>
        <RunDetails run={run} zone="UTC" narrow={narrow} />
      </MemoryRouter>
    </I18nProvider>,
  );

const withOrigin = (
  origin: unknown,
  extra: { base_now?: string | null; name?: string; config?: unknown; period?: unknown } = {},
) =>
  ({
    ...full,
    base_now: extra.base_now,
    record: {
      ...full.record,
      origin,
      strategy: { type: "margin_zone_e50", version: 2, name: extra.name ?? "eurusd_a" },
      period: { from: "2024-01-01", to: "2024-12-31" },
      config: extra.config ?? { fast: 10, params: { early_exit: true }, period: {} },
    },
  }) as unknown as Run;

const CONFIG_ORIGIN = {
  kind: "config",
  name: "eurusd_a",
  found: true,
  config: { fast: 10, params: { early_exit: false }, period: {} },
  set: ["params.early_exit"],
  period: { from: "2024-01-01", to: "2024-12-31" },
};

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
    // run-origin-2026-12-13 AC-13: one row per leaf, no JSON text for an object with leaves.
    expect(value("nested.a")).toBe("1");
    expect(screen.queryByText("nested")).toBeNull();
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

  // run-origin-2026-12-13 AC-6, AC-7, AC-12, AC-13
  it("opens with Edited from, one line per changed key, then Parameters with edited", () => {
    show(withOrigin(CONFIG_ORIGIN));
    const head = screen.getByRole("heading", { name: /Edited from eurusd_a/ });
    expect(head).toBeTruthy();
    const table = screen.getByRole("table", { name: "Changes from eurusd_a" });
    const row = within(table).getByText("params.early_exit").closest("tr") as HTMLElement;
    expect(row.textContent).toBe("params.early_exit" + "Off" + "→" + "On");
    expect(within(table).getAllByRole("row")).toHaveLength(2);
    expect(screen.queryByText(/Saved as/)).toBeNull();
    const params = screen.getByRole("heading", { name: "Parameters" }).closest("section");
    const key = within(params as HTMLElement).getByText("params.early_exit");
    expect(key.closest("div")?.textContent).toContain("edited");
    expect(
      within(params as HTMLElement)
        .getByText("fast")
        .closest("div")?.textContent,
    ).not.toContain("edited");
    // the origin block comes before Parameters, and Parameters before the other groups
    const order = screen.getAllByRole("heading", { level: 3 }).map((h) => h.textContent);
    expect(order.slice(0, 2)).toEqual(["Edited from eurusd_a", "Parameters"]);
    expect(order[2]).toBe("Run record");
  });

  it("names the type's default for a key the base did not set, and — for a missing side", () => {
    const origin = {
      ...CONFIG_ORIGIN,
      config: { fast: 10, params: { early_exit: false }, gone: 1, period: {} },
      set: ["fast"],
    };
    show(withOrigin(origin, { config: { fast: 10, params: { early_exit: true }, extra: 2 } }));
    const table = screen.getByRole("table", { name: "Changes from eurusd_a" });
    expect(within(table).getByText("params.early_exit").closest("tr")?.textContent).toBe(
      "params.early_exitmargin_zone_e50 default: Off→On",
    );
    expect(within(table).getByText("gone").closest("tr")?.textContent).toBe(
      "gonemargin_zone_e50 default: 1→—",
    );
    expect(within(table).getByText("extra").closest("tr")?.textContent).toBe("extra—→2");
  });

  it("shows the period line when the periods differ (AC-8)", () => {
    show(withOrigin({ ...CONFIG_ORIGIN, period: null }));
    const table = screen.getByRole("table", { name: "Changes from eurusd_a" });
    expect(within(table).getByText("period").closest("tr")?.textContent).toBe(
      "period—→2024-01-01 – 2024-12-31",
    );
  });

  it("says there are no changes (AC-9)", () => {
    const same = { fast: 10, params: { early_exit: true }, period: {} };
    show(withOrigin({ ...CONFIG_ORIGIN, config: same }));
    expect(screen.getByText("No changes: the run used", { exact: false }).textContent).toBe(
      "No changes: the run used eurusd_a as it was when the run started.",
    );
    expect(screen.queryByRole("table", { name: /Changes from/ })).toBeNull();
  });

  it("heads a defaults base with the type and says Saved as (AC-6, AC-12)", () => {
    const origin = { ...CONFIG_ORIGIN, kind: "defaults", name: "margin_zone_e50", set: [] };
    show(withOrigin(origin, { name: "test1" }));
    expect(
      screen.getByRole("heading", { name: /Edited from margin_zone_e50 defaults/ }),
    ).toBeTruthy();
    expect(screen.getByText(/Saved as/).textContent).toBe("Saved as test1");
    expect(
      screen.getByRole("table", { name: "Changes from margin_zone_e50 defaults" }),
    ).toBeTruthy();
  });

  it("says Saved as for a run renamed from its base's name (AC-12)", () => {
    show(withOrigin(CONFIG_ORIGIN, { name: "test1" }));
    expect(screen.getByText(/Saved as/).textContent).toBe("Saved as test1");
  });

  // AC-10
  it("tells whether the base changed or is gone, and keeps the lines", () => {
    const states = {
      same: null,
      changed: "eurusd_a has changed since this run.",
      gone: "eurusd_a no longer exists.",
    } as const;
    for (const [state, text] of Object.entries(states)) {
      const { unmount } = show(withOrigin(CONFIG_ORIGIN, { base_now: state }));
      const note = screen.queryByRole("note");
      if (text === null) expect(note).toBeNull();
      else expect(note?.textContent).toContain(text);
      expect(screen.getByText("params.early_exit", { selector: "td" })).toBeTruthy();
      unmount();
    }
  });

  it("says the defaults of a type changed (AC-10)", () => {
    const origin = { ...CONFIG_ORIGIN, kind: "defaults", name: "margin_zone_e50", set: [] };
    show(withOrigin(origin, { base_now: "changed", name: "" }));
    expect(screen.getByRole("note").textContent).toContain(
      "The defaults of margin_zone_e50 have changed since this run.",
    );
  });

  // AC-6, AC-12, AC-25 (DESIGN.md Edited from, phone)
  it("on a phone lists each line as key, then base → run, and Saved as on its own line", () => {
    show(withOrigin({ ...CONFIG_ORIGIN, period: null }, { name: "test1" }), true);
    expect(screen.queryByRole("table")).toBeNull();
    const list = screen.getByRole("list", { name: "Changes from eurusd_a" });
    const items = within(list).getAllByRole("listitem");
    expect(items.map((i) => i.textContent)).toEqual([
      "params.early_exitOff →to On",
      "period— →to 2024-01-01 – 2024-12-31",
    ]);
    // the arrow is hidden from screen readers, which read "to" in its place
    const first = items[0] as HTMLElement;
    const arrow = within(first).getByText("→");
    expect(arrow.getAttribute("aria-hidden")).toBe("true");
    expect(within(first).getByText("to").className).toContain("sr-only");
    // Saved as is its own line under the heading, with no dot
    const head = screen.getByRole("heading", { name: /Edited from eurusd_a/ });
    expect(head.nextElementSibling?.textContent).toBe("Saved as test1");
    expect(screen.queryByText("·")).toBeNull();
  });

  // AC-11
  it("says the origin was not recorded for a run without one or a base not found", () => {
    for (const origin of [
      undefined,
      { ...CONFIG_ORIGIN, found: false, config: null, set: [], period: null },
    ]) {
      const { unmount } = show(withOrigin(origin));
      expect(screen.getByRole("heading", { name: "Origin not recorded" })).toBeTruthy();
      expect(screen.queryByRole("table", { name: /Changes from/ })).toBeNull();
      expect(screen.queryByText("edited")).toBeNull();
      expect(screen.getByRole("heading", { name: "Parameters" })).toBeTruthy();
      unmount();
    }
  });

  // B3-drift-check AC-22
  it("AC-22: a replay's block is headed Replay of <run_id>, linked, with one line per changed key", () => {
    const replayed = "01JFZ8M3QK7T2V9C4XWB6N5RDY";
    const origin = {
      kind: "replay",
      name: replayed,
      found: true,
      config: { fast: 10, costs: { slippage_points: 0 }, period: {} },
      set: ["costs.slippage_points", "fast"],
      period: null,
    };
    show(withOrigin(origin, { config: { fast: 10, costs: { slippage_points: 2 } } }));
    const head = screen.getByRole("heading", { name: `Replay of ${replayed}` });
    expect(within(head).getByRole("link").getAttribute("href")).toBe(`/runs/${replayed}`);
    expect(screen.queryByText(/Edited from/)).toBeNull();
    const table = screen.getByRole("table", { name: "Changes from the replayed run" });
    expect(within(table).getByText("costs.slippage_points").closest("tr")?.textContent).toBe(
      "costs.slippage_points0→2",
    );
    expect(screen.queryByText("Saved as")).toBeNull();
  });

  it("AC-22: a replay that changes nothing says so", () => {
    const origin = {
      kind: "replay",
      name: "01JFZ8M3QK7T2V9C4XWB6N5RDY",
      found: true,
      config: { fast: 10, params: { early_exit: true }, period: {} },
      set: ["fast", "params.early_exit"],
      period: { from: "2024-01-01", to: "2024-12-31" },
    };
    show(withOrigin(origin, { config: { fast: 10, params: { early_exit: true } } }));
    expect(screen.getByText(/No changes: the replay used/)).toBeTruthy();
    expect(screen.queryByRole("table", { name: /Changes from/ })).toBeNull();
  });
});
