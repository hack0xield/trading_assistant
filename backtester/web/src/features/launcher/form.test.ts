import { describe, expect, it } from "vitest";
import {
  type Field,
  fieldsOf,
  isEdited,
  jobBody,
  mergeOverrides,
  overridesOf,
  problems,
  setPath,
  setValue,
  startDatasets,
  startPeriod,
  startValues,
  unknownKeys,
  whole,
} from "./form";

// The shape of `GET /api/v1/strategy-types` `config_schema` (pydantic's JSON Schema): `$defs` and
// `$ref`, a `oneOf` of risk modes, an `anyOf` of a number and a constant, `x-category` params.
const SCHEMA = {
  $defs: {
    Account: {
      additionalProperties: false,
      properties: {
        balance: { default: 100000.0, description: "Balance", exclusiveMinimum: 0, type: "number" },
        leverage: {
          default: 100,
          description: "Leverage",
          maximum: 1000,
          minimum: 1,
          type: "integer",
        },
      },
      type: "object",
    },
    Costs: {
      additionalProperties: false,
      properties: {
        spread_points: {
          anyOf: [
            { minimum: 0, type: "integer" },
            { const: "bar", type: "string" },
          ],
          description: "Spread",
        },
        min_spread_points: { default: 0, description: "Floor", minimum: 0, type: "integer" },
      },
      required: ["spread_points"],
      type: "object",
    },
    Params: {
      additionalProperties: false,
      properties: {
        take_profit: {
          default: "mz0",
          description: "TP",
          enum: ["mz0", "mz100"],
          type: "string",
          "x-category": "Exit",
        },
        early_exit: { default: true, description: "Early", type: "boolean", "x-category": "Exit" },
        zigzag_depth: {
          default: 12,
          description: "Depth",
          maximum: 100,
          minimum: 2,
          type: "integer",
          "x-category": "Entry",
        },
        levels: { default: [1, 2], description: "Levels", type: "array", "x-category": "Entry" },
      },
      type: "object",
    },
    Period: {
      properties: { from: { type: "string" }, to: { type: "string" } },
      required: ["from", "to"],
      type: "object",
    },
    Risk: {
      oneOf: [
        {
          additionalProperties: false,
          properties: {
            mode: { const: "fixed", default: "fixed", description: "How volume is set" },
            volume: { default: 1.0, description: "Lots", exclusiveMinimum: 0, type: "number" },
          },
          type: "object",
        },
        {
          additionalProperties: false,
          properties: {
            mode: { const: "percent", description: "How volume is set" },
            percent: { description: "Percent", exclusiveMinimum: 0, maximum: 10, type: "number" },
          },
          required: ["mode", "percent"],
          type: "object",
        },
      ],
    },
    Timeframe: { enum: ["M1", "H1"], type: "string" },
  },
  additionalProperties: false,
  properties: {
    type: { const: "demo", type: "string" },
    instruments: { items: { type: "string" }, maxItems: 1, minItems: 1, type: "array" },
    timeframes: { items: { $ref: "#/$defs/Timeframe" }, maxItems: 1, minItems: 1, type: "array" },
    costs: { $ref: "#/$defs/Costs" },
    params: { $ref: "#/$defs/Params" },
    risk: { $ref: "#/$defs/Risk" },
    account: { $ref: "#/$defs/Account" },
    period: { $ref: "#/$defs/Period" },
    datasets: { items: { type: "string" }, type: "array" },
  },
  required: ["type", "instruments", "timeframes", "costs", "params"],
  type: "object",
};

const CONFIG = {
  type: "demo",
  instruments: ["EURUSD"],
  timeframes: ["H1"],
  risk: { volume: 2 },
  costs: { spread_points: "bar", min_spread_points: 4 },
  params: { take_profit: "mz100" },
  datasets: ["cme_margins", "trading_calendar@7"],
  period: { from: "2020-10-01", to: "2026-09-30" },
};

const fields = fieldsOf(SCHEMA);
const field = (key: string) => fields.find((f) => f.key === key) as Field;
const PERIOD = { from: "2021-01-01", to: "2021-12-31" };

// AC-2, AC-4–AC-6
describe("fieldsOf", () => {
  it("groups fields by AC-4: fixed groups, then params categories in schema order", () => {
    expect(fields.map((f) => `${f.group}:${f.key}`)).toEqual([
      "instrument:instruments",
      "instrument:timeframes",
      "risk:risk.mode",
      "risk:risk.volume",
      "risk:risk.percent",
      "costs:costs.spread_points",
      "costs:costs.min_spread_points",
      "account:account.balance",
      "account:account.leverage",
      "Exit:params.take_profit",
      "Exit:params.early_exit",
      "Entry:params.zigzag_depth",
      "Entry:params.levels",
    ]);
  });

  it("gives each kind its control, default, range, choices and unit (AC-5, AC-6)", () => {
    expect(field("instruments")).toMatchObject({ control: "symbol", required: true });
    expect(field("timeframes")).toMatchObject({ control: "choice", choices: [["M1"], ["H1"]] });
    expect(field("risk.mode")).toMatchObject({
      control: "choice",
      choices: ["fixed", "percent"],
      default: "fixed",
    });
    expect(field("risk.volume")).toMatchObject({
      control: "number",
      default: 1,
      unit: "lots",
      when: { key: "risk.mode", value: "fixed" },
      range: { min: 0, minOpen: true, integer: false },
    });
    expect(field("risk.percent")).toMatchObject({ required: true, unit: "%" });
    expect(field("costs.spread_points")).toMatchObject({
      control: "number",
      choices: ["bar"],
      required: true,
      unit: "pts",
      range: { min: 0, integer: true },
    });
    expect(field("costs.spread_points").default).toBeUndefined();
    expect(field("account.leverage")).toMatchObject({
      range: { min: 1, max: 1000, integer: true },
      default: 100,
    });
    expect(field("params.take_profit")).toMatchObject({
      control: "choice",
      choices: ["mz0", "mz100"],
      description: "TP",
    });
    expect(field("params.early_exit")).toMatchObject({ control: "boolean", default: true });
    expect(field("params.levels")).toMatchObject({ control: "json", default: [1, 2] });
  });
});

// AC-2, AC-3
describe("startValues", () => {
  it("fills every field with its schema default, empty where it has none (AC-2)", () => {
    expect(startValues(SCHEMA)).toEqual({
      type: "demo",
      risk: { mode: "fixed", volume: 1 },
      costs: { min_spread_points: 0 },
      account: { balance: 100000, leverage: 100 },
      params: { take_profit: "mz0", early_exit: true, zigzag_depth: 12, levels: [1, 2] },
    });
  });

  it("takes a config's values and the default where it leaves a field out (AC-3)", () => {
    const v = startValues(SCHEMA, CONFIG);
    expect(v).toEqual({
      type: "demo",
      instruments: ["EURUSD"],
      timeframes: ["H1"],
      risk: { mode: "fixed", volume: 2 },
      costs: { spread_points: "bar", min_spread_points: 4 },
      account: { balance: 100000, leverage: 100 },
      params: { take_profit: "mz100", early_exit: true, zigzag_depth: 12, levels: [1, 2] },
    });
    expect(startPeriod(CONFIG)).toEqual({ from: "2020-10-01", to: "2026-09-30" });
    expect(startDatasets(CONFIG)).toEqual(["cme_margins", "trading_calendar@7"]);
    expect(startPeriod()).toEqual({ from: "", to: "" });
  });

  it("keeps a percent risk without the fixed mode's volume", () => {
    const v = startValues(SCHEMA, { ...CONFIG, risk: { mode: "percent", percent: 1 } });
    expect(v.risk).toEqual({ mode: "percent", percent: 1 });
  });
});

// AC-7
describe("isEdited and setValue", () => {
  it("marks a value that differs from the start, not one put back", () => {
    const start = startValues(SCHEMA, CONFIG);
    const edited = setValue(fields, start, "params.zigzag_depth", 20);
    expect(isEdited(start, edited, "params.zigzag_depth")).toBe(true);
    expect(isEdited(start, edited, "params.take_profit")).toBe(false);
    const back = setValue(fields, edited, "params.zigzag_depth", 12);
    expect(isEdited(start, back, "params.zigzag_depth")).toBe(false);
  });

  it("switching the risk mode drops the other mode's keys and fills the new defaults", () => {
    const start = startValues(SCHEMA);
    const percent = setValue(fields, start, "risk.mode", "percent");
    expect(percent.risk).toEqual({ mode: "percent" });
    expect(setValue(fields, percent, "risk.mode", "fixed").risk).toEqual({
      mode: "fixed",
      volume: 1,
    });
  });
});

// AC-8
describe("problems", () => {
  const good = startValues(SCHEMA, CONFIG);

  it("is empty for a valid form", () => {
    expect(problems(fields, good, PERIOD)).toEqual({});
  });

  it("names an empty required field, a value out of range or choices, and the period", () => {
    let v = setValue(fields, good, "instruments", undefined);
    v = setValue(fields, v, "params.zigzag_depth", 101);
    v = setValue(fields, v, "account.balance", 0);
    v = setValue(fields, v, "params.take_profit", "mz50");
    v = setValue(fields, v, "costs.spread_points", "abc");
    v = setValue(fields, v, "account.leverage", 1.5);
    v = setValue(fields, v, "risk.mode", "percent");
    expect(problems(fields, v, { from: "2021-02-30", to: "" })).toEqual({
      instruments: "Required: the schema gives no default",
      "params.zigzag_depth": "Must be 2 to 100",
      "account.balance": "Must be above 0",
      "params.take_profit": "Not one of: mz0, mz100",
      "costs.spread_points": "Not a number",
      "account.leverage": "Must be a whole number",
      "risk.percent": "Required: the schema gives no default",
      "period.from": "Not a day: YYYY-MM-DD",
      "period.to": "Required: the schema gives no default",
    });
  });

  it("refuses a period that ends before it starts", () => {
    expect(problems(fields, good, { from: "2021-02-01", to: "2021-01-31" })).toEqual({
      "period.to": "Before period.from",
    });
  });

  it("takes the constant of a number-or-constant field and a fixed spread", () => {
    expect(problems(fields, setValue(fields, good, "costs.spread_points", 3), PERIOD)).toEqual({});
  });
});

// AC-26
describe("unknownKeys", () => {
  it("lists keys the schema no longer has, and keys of another risk mode", () => {
    const config = {
      ...CONFIG,
      extra: 1,
      params: { take_profit: "mz0", old_depth: 3 },
      risk: { mode: "fixed", volume: 1, percent: 2 },
    };
    expect(unknownKeys(SCHEMA, startValues(SCHEMA, config))).toEqual([
      "risk.percent",
      "params.old_depth",
      "extra",
    ]);
    expect(unknownKeys(SCHEMA, startValues(SCHEMA, CONFIG))).toEqual([]);
  });
});

// B4-api AC-17, AC-12, AC-21
describe("overridesOf", () => {
  const base = whole(startValues(SCHEMA, CONFIG), startDatasets(CONFIG));

  it("is null when nothing changed", () => {
    expect(overridesOf(base, structuredClone(base))).toBeNull();
  });

  it("merged back over its base gives the form's values, for every field kind", () => {
    let v = startValues(SCHEMA, CONFIG);
    v = setValue(fields, v, "instruments", ["GBPUSD"]); // symbol
    v = setValue(fields, v, "timeframes", ["M1"]); // choice of a one-item list
    v = setValue(fields, v, "params.take_profit", "mz0"); // choice
    v = setValue(fields, v, "params.early_exit", false); // boolean
    v = setValue(fields, v, "params.zigzag_depth", 30); // number
    v = setValue(fields, v, "costs.spread_points", 5); // number in place of a constant
    v = setValue(fields, v, "account.balance", 5000);
    const form = whole(v, ["cme_margins@4", "trading_calendar@7"]);
    const overrides = overridesOf(base, form);
    expect(overrides).toEqual({
      instruments: ["GBPUSD"],
      timeframes: ["M1"],
      params: { take_profit: "mz0", early_exit: false, zigzag_depth: 30 },
      costs: { spread_points: 5 },
      account: { balance: 5000 },
      datasets: ["cme_margins@4", "trading_calendar@7"],
    });
    expect(mergeOverrides(base, overrides)).toEqual(form);
  });

  it("gives a dropped key as null, which merging deletes (D-6)", () => {
    const { extra: _, ...form } = { ...base, extra: 1 };
    const dropped = { ...form, risk: { mode: "percent", percent: 2 } };
    const overrides = overridesOf({ ...base, extra: 1 }, dropped);
    expect(overrides).toEqual({ extra: null, risk: { mode: "percent", percent: 2, volume: null } });
    expect(mergeOverrides({ ...base, extra: 1 }, overrides)).toEqual(dropped);
  });

  it("merges as a JSON merge patch: a null for a missing key changes nothing (6.18)", () => {
    expect(mergeOverrides({ a: 1, n: { x: 1 } }, { gone: null, o: { k: null, m: 1 } })).toEqual({
      a: 1,
      n: { x: 1 },
      o: { m: 1 },
    });
    expect(mergeOverrides({ a: 1 }, { a: { k: null } })).toEqual({ a: {} });
  });

  it("sends a list whole and an object key by key", () => {
    const form = { ...base, params: { ...(base.params as object), levels: [1, 2, 3] } };
    expect(overridesOf(base, form)).toEqual({ params: { levels: [1, 2, 3] } });
  });
});

describe("jobBody", () => {
  const start = startValues(SCHEMA, CONFIG);
  const datasets = startDatasets(CONFIG);
  const base = whole(start, datasets);
  const edited = setValue(fields, start, "params.zigzag_depth", 20);

  it("sends a config's name with only what differs from it (AC-12)", () => {
    const origin = { kind: "config" as const, strategy: "demo/eurusd", base };
    expect(jobBody(origin, edited, PERIOD, datasets)).toEqual({
      strategy: "demo/eurusd",
      from: "2021-01-01",
      to: "2021-12-31",
      overrides: { params: { zigzag_depth: 20 } },
    });
    expect(jobBody(origin, start, PERIOD, datasets)).toEqual({
      strategy: "demo/eurusd",
      from: "2021-01-01",
      to: "2021-12-31",
    });
  });

  it("sends the whole config from a type's defaults (AC-13)", () => {
    const body = jobBody({ kind: "defaults", type: "demo" }, edited, PERIOD, datasets);
    expect(body).toEqual({
      config: { ...whole(edited, datasets), period: PERIOD },
      from: "2021-01-01",
      to: "2021-12-31",
    });
  });

  it("sends a rerun with what differs from the run's config (AC-21)", () => {
    const origin = { kind: "rerun" as const, runId: "01JFZ8M3QK7T2V9C4XWB6N5RDA", base };
    expect(jobBody(origin, edited, PERIOD, datasets)).toEqual({
      rerun_of: "01JFZ8M3QK7T2V9C4XWB6N5RDA",
      from: "2021-01-01",
      to: "2021-12-31",
      overrides: { params: { zigzag_depth: 20 } },
    });
  });

  it("sends each key the form dropped as null, with the run or config name (AC-12, AC-21)", () => {
    const runId = "01JFZ8M3QK7T2V9C4XWB6N5RDA";
    const percent = setValue(
      fields,
      setValue(fields, start, "risk.mode", "percent"),
      "risk.percent",
      1,
    );
    const risk = { mode: "percent", percent: 1, volume: null };
    expect(jobBody({ kind: "rerun", runId, base }, percent, PERIOD, datasets)).toEqual({
      rerun_of: runId,
      from: "2021-01-01",
      to: "2021-12-31",
      overrides: { risk },
    });
    const origin = { kind: "config" as const, strategy: "demo/eurusd", base };
    const body = jobBody(origin, percent, PERIOD, datasets);
    expect(body).toEqual({
      strategy: "demo/eurusd",
      from: "2021-01-01",
      to: "2021-12-31",
      overrides: { risk },
    });
    expect("config" in body).toBe(false);
  });

  it("sends a removed unknown key as null (AC-26, AC-12)", () => {
    const old = { ...CONFIG, extra: 1, params: { take_profit: "mz0", old_depth: 3 } };
    const from = startValues(SCHEMA, old);
    const origin = {
      kind: "config" as const,
      strategy: "demo/eurusd",
      base: whole(from, datasets),
    };
    const removed = setPath(setPath(from, "extra", undefined), "params.old_depth", undefined);
    expect(jobBody(origin, removed, PERIOD, datasets)).toEqual({
      strategy: "demo/eurusd",
      from: "2021-01-01",
      to: "2021-12-31",
      overrides: { extra: null, params: { old_depth: null } },
    });
  });
});
