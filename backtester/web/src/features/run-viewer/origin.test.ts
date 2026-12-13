import { describe, expect, it } from "vitest";
import { changedLines, leafRows, type Origin } from "./origin";

const period = { from: "2025-01-01", to: "2025-06-30" };
const eurusd: Origin = {
  kind: "config",
  name: "eurusd_a",
  found: true,
  config: {
    type: "margin_zone_e50",
    costs: { min_spread_points: 4 },
    params: { early_exit: false, zigzag_depth: 12 },
    period,
  },
  set: ["costs.min_spread_points", "params.early_exit", "type"],
  period,
};

// run-origin-2026-12-13 AC-13
describe("leafRows", () => {
  it("lists each leaf as a dotted path, keeps lists and empty objects whole, drops period", () => {
    expect(
      leafRows({
        type: "t",
        instruments: ["EURUSD"],
        risk: { mode: "fixed", extra: {} },
        period,
      }),
    ).toEqual([
      { key: "type", value: "t" },
      { key: "instruments", value: ["EURUSD"] },
      { key: "risk.mode", value: "fixed" },
      { key: "risk.extra", value: {} },
    ]);
  });

  it("lists the top-level keys in the run config's own order, though record.json sorts them", () => {
    const sorted = {
      account: { balance: 1 },
      broker: 1,
      costs: { spread_points: "bar", commission_per_lot: 0 },
      datasets: [],
      instruments: ["EURUSD"],
      params: { slow: 30, fast: 10 },
      risk: { mode: "fixed" },
      timeframes: ["H1"],
      type: "t",
    };
    expect(leafRows(sorted).map((r) => r.key)).toEqual([
      "type",
      "instruments",
      "timeframes",
      "costs.spread_points",
      "costs.commission_per_lot",
      "params.slow",
      "params.fast",
      "risk.mode",
      "account.balance",
      "datasets",
      "broker",
    ]);
  });
});

// AC-6, AC-7, AC-8
describe("changedLines", () => {
  it("gives the keys that differ with the base's and the run's values", () => {
    const run = {
      type: "margin_zone_e50",
      costs: { min_spread_points: 6 },
      params: { early_exit: true, zigzag_depth: 12 },
      period,
    };
    const { lines, period: p } = changedLines(eurusd, run, period);
    expect(lines).toEqual([
      { key: "costs.min_spread_points", base: 4, run: 6, baseIsDefault: false },
      { key: "params.early_exit", base: false, run: true, baseIsDefault: false },
    ]);
    expect(p).toBeNull();
  });

  it("marks a base value its config did not set as the type's default (AC-7)", () => {
    const run = {
      type: "margin_zone_e50",
      costs: { min_spread_points: 4 },
      params: { early_exit: false, zigzag_depth: 20 },
    };
    const { lines } = changedLines(eurusd, run, period);
    expect(lines).toEqual([{ key: "params.zigzag_depth", base: 12, run: 20, baseIsDefault: true }]);
  });

  it("leaves a side without a value undefined, on either side", () => {
    const base: Origin = {
      ...eurusd,
      kind: "defaults",
      config: { type: "t", old: 1 },
      set: [],
      period: null,
    };
    const { lines, period: p } = changedLines(base, { type: "t", instruments: ["EURUSD"] }, period);
    expect(lines).toEqual([
      { key: "instruments", base: undefined, run: ["EURUSD"], baseIsDefault: false },
      { key: "old", base: 1, run: undefined, baseIsDefault: true },
    ]);
    expect(p).toEqual({ base: null, run: period });
  });

  it("gives a period line when the periods differ, and none for equal ones (AC-8)", () => {
    const other = { from: "2025-02-01", to: "2025-06-30" };
    const run = { ...eurusd.config } as Record<string, unknown>;
    expect(changedLines(eurusd, run, other).period).toEqual({ base: period, run: other });
    expect(changedLines(eurusd, run, period)).toEqual({ lines: [], period: null });
  });

  it("compares nested lists and objects by value", () => {
    const base: Origin = { ...eurusd, config: { a: [1, { b: 2 }] } };
    expect(changedLines(base, { a: [1, { b: 2 }] }, period).lines).toEqual([]);
    expect(changedLines(base, { a: [1, { b: 3 }] }, period).lines).toHaveLength(1);
  });
});
