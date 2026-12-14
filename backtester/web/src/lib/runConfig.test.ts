import { describe, expect, it } from "vitest";
import { BAR_COSTS, runConfig } from "./runConfig";

const CONFIG = { type: "demo", instruments: ["EURUSD"], params: { depth: 12 } };
const OWN = { spread_points: 7, min_spread_points: 0, commission_per_lot: 3.5, slippage_points: 1 };

// B3-live-launcher D-9
describe("runConfig", () => {
  it("AC-54 holds D-9's bar Costs", () => {
    expect(BAR_COSTS).toEqual({
      spread_points: "bar",
      min_spread_points: 0,
      commission_per_lot: 0,
      slippage_points: 0,
    });
  });

  it("AC-54 fills the bar Costs into a live run's config that holds none", () => {
    const record = { mode: "live" as const, config: { ...CONFIG } };
    expect(runConfig(record)).toEqual({ ...CONFIG, costs: BAR_COSTS });
    expect(record.config).toEqual(CONFIG); // the record is not changed
  });

  it("AC-57 keeps the Costs a record holds, and fills nothing outside a live run", () => {
    const own = { ...CONFIG, costs: OWN };
    expect(runConfig({ mode: "live", config: own })).toEqual(own);
    expect(runConfig({ mode: "signal", config: own })).toEqual(own);
    expect(runConfig({ config: own })).toEqual(own);
    expect(runConfig({ mode: "signal", config: CONFIG })).toEqual(CONFIG);
    expect(runConfig({ mode: null, config: CONFIG })).toEqual(CONFIG);
  });
});
