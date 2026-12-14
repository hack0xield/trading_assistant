// The Launch form's model (B4-launcher AC-2–AC-8, AC-12, AC-13, AC-21, AC-26): fields read from a
// type's config JSON Schema, the values the form starts from, its checks and the job it sends.
// The API's 422 stays the final word (plan 1.5); these checks only keep Run from sending what the
// schema plainly refuses.

import type { MtAccount } from "@/api/queries";
import type { components } from "@/api/schema";
import { type Translate, tEn } from "@/lib/i18n";
import { choiceText } from "@/lib/values";

type Json = Record<string, unknown>;
type Node = Record<string, unknown>;

/** The fixed groups, in their order; then one group per `params` category, then `other` (AC-4). */
export const FIXED_GROUPS = ["instrument", "risk", "costs", "account", "datasets"] as const;

export type Range = {
  min?: number;
  max?: number;
  /** `min` itself is not allowed (`exclusiveMinimum`). */
  minOpen?: boolean;
  maxOpen?: boolean;
  integer: boolean;
};

export type Field = {
  /** The dotted config key, e.g. `params.zigzag_depth`. */
  key: string;
  /** One of `FIXED_GROUPS`, a `params` category (`x-category`), `params` or `other`. */
  group: string;
  /** `number` may also take the constants in `choices` (`spread_points` `"bar"`); `fixed` is a
   * value the schema allows only one of, shown as text (plan 1.4). */
  control: "number" | "boolean" | "choice" | "symbol" | "json" | "fixed";
  description: string;
  default?: unknown;
  /** The one value of a `fixed` field. */
  fixed?: unknown;
  range?: Range;
  choices?: unknown[];
  unit?: string;
  required: boolean;
  /** Shown and checked only while the value at `key` equals `value` (a `oneOf` of modes). */
  when?: { key: string; value: unknown };
};

export type Period = { from: string; to: string };

/** What a Launch press does (B3-live-launcher AC-1). */
export type Mode = "backtest" | "live" | "signal";

/** The form as 2.6's start sends it: the mode and the send-signals choice beside the values
 * (B3-live-launcher AC-3). */
export type LaunchForm = {
  mode: Mode;
  signals: boolean;
  values: Values;
  period: Period;
  datasets: string[];
};

/** The press `?mode=` names; anything else is Backtest (B3-live-launcher AC-2). */
export const modeOf = (text: string | null): Mode =>
  text === "live" || text === "signal" ? text : "backtest";

/** The config without `period` and `datasets`, which the form keeps apart. */
export type Values = Json;

export type Origin =
  | { kind: "config"; strategy: string; base: Values }
  | { kind: "defaults"; type: string }
  | { kind: "rerun"; runId: string; base: Values };

/** A job body; `seed` and `accept_short_history` are left out so a rerun keeps its run's seed. */
export type JobBody = Partial<components["schemas"]["JobIn"]>;

/** A live start body, `LiveStartIn`. */
export type LiveBody = components["schemas"]["LiveStartIn"];

const isObject = (v: unknown): v is Json =>
  typeof v === "object" && v !== null && !Array.isArray(v);

/** Deep equality of JSON values; key order does not count. */
export function equal(a: unknown, b: unknown): boolean {
  if (a === b) return true;
  if (Array.isArray(a) && Array.isArray(b))
    return a.length === b.length && a.every((v, i) => equal(v, b[i]));
  if (isObject(a) && isObject(b)) {
    const ka = Object.keys(a).filter((k) => a[k] !== undefined);
    const kb = Object.keys(b).filter((k) => b[k] !== undefined);
    return ka.length === kb.length && ka.every((k) => equal(a[k], b[k]));
  }
  return false;
}

export function getPath(obj: unknown, key: string): unknown {
  let at: unknown = obj;
  for (const part of key.split(".")) {
    if (!isObject(at)) return undefined;
    at = at[part];
  }
  return at;
}

/** A copy of `obj` with `value` at `key`; `undefined` removes the key. */
export function setPath(obj: Json, key: string, value: unknown): Json {
  const [head, ...rest] = key.split(".") as [string, ...string[]];
  const out = { ...obj };
  if (rest.length === 0) {
    if (value === undefined) delete out[head];
    else out[head] = value;
    return out;
  }
  const inner = isObject(obj[head]) ? (obj[head] as Json) : {};
  out[head] = setPath(inner, rest.join("."), value);
  return out;
}

// --- Fields ---------------------------------------------------------------------------------

function resolver(schema: Node) {
  const defs = (schema.$defs ?? {}) as Record<string, Node>;
  return function resolve(node: unknown): Node {
    if (!isObject(node)) return {};
    const ref = node.$ref;
    if (typeof ref === "string" && ref.startsWith("#/$defs/")) {
      const target = defs[ref.slice("#/$defs/".length)] ?? {};
      const { $ref: _, ...rest } = node;
      return { ...resolve(target), ...rest };
    }
    return node;
  };
}

const UNITS: [RegExp, string][] = [
  [/points$/, "pts"],
  [/(^|_)bars$/, "bars"],
  [/(^|\.)volume$/, "lots"],
  [/(balance|money|per_lot)$/, "USD"],
  [/percent$/, "%"],
];

const unitOf = (key: string) => UNITS.find(([re]) => re.test(key))?.[1];

const constsOf = (options: unknown[], resolve: (n: unknown) => Node): unknown[] | null => {
  const out: unknown[] = [];
  for (const o of options) {
    const r = resolve(o);
    if ("const" in r) out.push(r.const);
    else if (Array.isArray(r.enum)) out.push(...r.enum);
    else return null;
  }
  return out;
};

function rangeOf(node: Node): Range {
  const num = (v: unknown) => (typeof v === "number" ? v : undefined);
  const range: Range = { integer: node.type === "integer" };
  const min = num(node.minimum) ?? num(node.exclusiveMinimum);
  const max = num(node.maximum) ?? num(node.exclusiveMaximum);
  if (min !== undefined) {
    range.min = min;
    range.minOpen = num(node.minimum) === undefined;
  }
  if (max !== undefined) {
    range.max = max;
    range.maxOpen = num(node.maximum) === undefined;
  }
  return range;
}

const isNumberNode = (n: Node) => n.type === "number" || n.type === "integer";

/** The one value the schema allows at `node`, or `undefined`: a `const`, an `enum` of one item,
 * or an array of all n items of `items.enum`, each once, in schema order (plan 1.4). */
function onlyValue(node: Node, resolve: (n: unknown) => Node): unknown {
  if ("const" in node) return node.const;
  if (Array.isArray(node.enum) && node.enum.length === 1) return node.enum[0];
  if (node.type !== "array" || node.uniqueItems !== true) return undefined;
  const items = resolve(node.items).enum;
  if (!Array.isArray(items)) return undefined;
  const n = items.length;
  return n > 0 && node.minItems === n && node.maxItems === n ? [...items] : undefined;
}

/** The control of one leaf: AC-5, `fixed` (fixes AC-1, AC-2) or `json` (AC-6). */
function leaf(key: string, node: Node, resolve: (n: unknown) => Node): Partial<Field> {
  const only = onlyValue(node, resolve);
  if (only !== undefined) return { control: "fixed", fixed: only };
  if (key === "instruments") return { control: "symbol" };
  if (node.type === "boolean") return { control: "boolean" };
  if (Array.isArray(node.enum)) return { control: "choice", choices: node.enum };
  if (isNumberNode(node)) return { control: "number", range: rangeOf(node), unit: unitOf(key) };
  const options = (node.oneOf ?? node.anyOf) as unknown[] | undefined;
  if (Array.isArray(options)) {
    const consts = constsOf(options, resolve);
    if (consts) return { control: "choice", choices: consts };
    const numbers = options.map(resolve).filter(isNumberNode);
    const rest = options.map(resolve).filter((o) => !isNumberNode(o));
    const restConsts = constsOf(rest, resolve);
    if (numbers.length === 1 && restConsts) {
      const n = numbers[0] as Node;
      return { control: "number", range: rangeOf(n), choices: restConsts, unit: unitOf(key) };
    }
  }
  if (node.type === "array" && node.maxItems === 1) {
    const items = resolve(node.items);
    if (Array.isArray(items.enum))
      return { control: "choice", choices: items.enum.map((v) => [v]) };
  }
  return { control: "json" };
}

const TOP_GROUPS: Record<string, string> = {
  instruments: "instrument",
  timeframes: "instrument",
  risk: "risk",
  costs: "costs",
  account: "account",
};

/** The form's fields of a type's config schema (`GET /api/v1/strategy-types`), grouped and
 * ordered by AC-4; `type`, `period` and `datasets` have rows of their own. */
export function fieldsOf(schema: Record<string, unknown>): Field[] {
  const resolve = resolver(schema);
  const fields: Field[] = [];
  const push = (key: string, node: Node, group: string, required: boolean, extra = {}) => {
    const description = typeof node.description === "string" ? node.description : "";
    const field = { key, group, description, required, ...leaf(key, node, resolve), ...extra };
    if ("default" in node) (field as Field).default = node.default;
    fields.push(field as Field);
  };
  const walk = (prefix: string, node: Node, group: (key: string, n: Node) => string) => {
    const required = (node.required ?? []) as string[];
    for (const [name, raw] of Object.entries((node.properties ?? {}) as Record<string, Node>)) {
      const key = prefix ? `${prefix}.${name}` : name;
      const child = {
        ...resolve(raw),
        ...(raw.default !== undefined ? { default: raw.default } : {}),
      };
      push(key, child, group(key, child), required.includes(name));
    }
  };
  const top = resolve(schema);
  const topRequired = (top.required ?? []) as string[];
  for (const [name, raw] of Object.entries((top.properties ?? {}) as Record<string, Node>)) {
    if (name === "type" || name === "period" || name === "datasets") continue;
    const node = resolve(raw);
    const group = TOP_GROUPS[name] ?? (name === "params" ? "params" : "other");
    const variants = Array.isArray(node.oneOf) ? (node.oneOf as unknown[]).map(resolve) : [];
    const modes = variants.map((v) => resolve(getPath(v, "properties.mode")));
    if (variants.length > 0 && modes.every((m) => "const" in m)) {
      // A `oneOf` of modes (risk): a choice of mode, then each mode's own fields (AC-5).
      const first = modes.find((m) => "default" in m);
      const mode = {
        description: String(modes[0]?.description ?? ""),
        ...(first ? { default: first.default } : {}),
        oneOf: modes.map((m) => ({ const: m.const })),
      };
      push(`${name}.mode`, mode, group, topRequired.includes(name) && !first);
      variants.forEach((v, i) => {
        const required = (v.required ?? []) as string[];
        for (const [prop, raw] of Object.entries((v.properties ?? {}) as Record<string, Node>)) {
          if (prop === "mode") continue;
          const when = { key: `${name}.mode`, value: modes[i]?.const };
          push(`${name}.${prop}`, resolve(raw), group, required.includes(prop), { when });
        }
      });
    } else if (node.type === "object" && isObject(node.properties)) {
      walk(name, node, (_, n) =>
        name === "params" && typeof n["x-category"] === "string" ? n["x-category"] : group,
      );
    } else {
      push(name, node, group, topRequired.includes(name));
    }
  }
  const order = [...FIXED_GROUPS] as string[];
  for (const f of fields) if (!order.includes(f.group) && f.group !== "other") order.push(f.group);
  order.push("other");
  return fields
    .map((f, i) => ({ f, i }))
    .sort((a, b) => order.indexOf(a.f.group) - order.indexOf(b.f.group) || a.i - b.i)
    .map(({ f }) => f);
}

/** Whether `field` applies to `values` (its mode is the chosen one). */
export const applies = (field: Field, values: Values) =>
  !field.when || equal(getPath(values, field.when.key), field.when.value);

// --- Values ---------------------------------------------------------------------------------

/** The values a form starts from: `config` (without `period` and `datasets`) or nothing, with
 * each field it leaves out at its schema default, or at its one value if the type fixes it
 * (AC-2, AC-3; fixes AC-1). */
export function startValues(schema: Record<string, unknown>, config?: Json): Values {
  const { period: _p, datasets: _d, ...rest } = structuredClone(config ?? {});
  let values: Values = rest;
  const type = getPath(schema, "properties.type.const");
  if (values.type === undefined && typeof type === "string") values.type = type;
  for (const field of fieldsOf(schema)) {
    const fill = field.control === "fixed" ? field.fixed : field.default;
    if (fill === undefined || getPath(values, field.key) !== undefined) continue;
    if (!applies(field, values)) continue;
    values = setPath(values, field.key, structuredClone(fill));
  }
  return values;
}

/** The period of a config, or empty days. */
export const startPeriod = (config?: Json): Period => {
  const p = config?.period;
  return {
    from: typeof getPath(p, "from") === "string" ? (getPath(p, "from") as string) : "",
    to: typeof getPath(p, "to") === "string" ? (getPath(p, "to") as string) : "",
  };
};

/** The dataset choices of a config: `<name>` or `<name>@<n>` (AC-10). */
export const startDatasets = (config?: Json): string[] =>
  Array.isArray(config?.datasets) ? config.datasets.filter((d) => typeof d === "string") : [];

/** `values` with `value` at `key`. Choosing a mode drops the keys of the other modes and fills
 * the new mode's fields from `start`, the values the page opened with, when that mode is the one
 * it opened with, else from their defaults (fixes AC-7, D-6). */
export function setValue(
  fields: Field[],
  values: Values,
  key: string,
  value: unknown,
  start: Values,
): Values {
  let out = setPath(values, key, value);
  const dependent = fields.filter((f) => f.when?.key === key);
  if (dependent.length === 0) return out;
  for (const f of dependent) {
    if (applies(f, out)) {
      if (getPath(out, f.key) !== undefined) continue;
      const opened = applies(f, start) ? getPath(start, f.key) : undefined;
      const fill = opened !== undefined ? opened : f.default;
      if (fill !== undefined) out = setPath(out, f.key, structuredClone(fill));
    } else if (!dependent.some((g) => g.key === f.key && applies(g, out))) {
      out = setPath(out, f.key, undefined);
    }
  }
  return out;
}

/** Whether the value at `key` differs from the one the form started from (AC-7). */
export const isEdited = (start: Json, values: Json, key: string) =>
  !equal(getPath(start, key), getPath(values, key));

/** Which of a row's buttons show (fixes AC-8–AC-10): Undo edit while `value` differs from `start`,
 * the value the page opened with; Set to default while it differs from the type's default, unless
 * Undo edit would set that same value. A fixed field has neither. */
export function rowActions(
  field: Field,
  value: unknown,
  start: unknown,
): { undo: boolean; toDefault: boolean } {
  if (field.control === "fixed") return { undo: false, toDefault: false };
  const undo = !equal(value, start);
  const hasDefault = field.default !== undefined;
  const toDefault =
    hasDefault && !equal(value, field.default) && !(undo && equal(start, field.default));
  return { undo, toDefault };
}

/** The keys of `config` that the schema has no field for (AC-26), dotted. */
export function unknownKeys(schema: Record<string, unknown>, config: Json): string[] {
  const fields = fieldsOf(schema).filter((f) => applies(f, config));
  const known = new Set(["type", "period", "datasets", ...fields.map((f) => f.key)]);
  const all = fieldsOf(schema).map((f) => f.key);
  const out: string[] = [];
  const walk = (prefix: string, obj: Json) => {
    for (const [k, v] of Object.entries(obj)) {
      if (v === undefined) continue;
      const key = prefix ? `${prefix}.${k}` : k;
      if (known.has(key)) continue;
      if (isObject(v) && all.some((f) => f.startsWith(`${key}.`))) walk(key, v);
      else out.push(key);
    }
  };
  walk("", config);
  return out;
}

// --- Checks ---------------------------------------------------------------------------------

const DAY = /^\d{4}-\d{2}-\d{2}$/;

/** Whether `text` is a real `YYYY-MM-DD` day. */
export function isDay(text: string): boolean {
  if (!DAY.test(text)) return false;
  const [y, m, d] = text.split("-").map(Number) as [number, number, number];
  const at = new Date(Date.UTC(y, m - 1, d));
  return at.getUTCFullYear() === y && at.getUTCMonth() === m - 1 && at.getUTCDate() === d;
}

const number = (n: number) => n.toLocaleString("en-US", { maximumFractionDigits: 10 });

/** `2 to 100`, `above 0`, `0 or more`, `above 0, up to 10` (DESIGN.md Field row). */
export function rangeText(range: Range, t: Translate = tEn): string | null {
  const { min, max, minOpen, maxOpen } = range;
  if (min !== undefined && max !== undefined && !minOpen && !maxOpen)
    return t("range_between", { min: number(min), max: number(max) });
  const parts: string[] = [];
  if (min !== undefined)
    parts.push(t(minOpen ? "range_above" : "range_at_least", { min: number(min) }));
  if (max !== undefined)
    parts.push(t(maxOpen ? "range_below" : "range_at_most", { max: number(max) }));
  return parts.length > 0 ? parts.join(", ") : null;
}

const empty = (v: unknown) => v === undefined || v === null || v === "";

function problemOf(field: Field, v: unknown, t: Translate): string | null {
  if (empty(v) || (field.control === "symbol" && empty(Array.isArray(v) ? v[0] : v)))
    return field.required ? t("form_required") : null;
  // A value shown as JSON text or fixed by the type is checked only for being there (fixes AC-4).
  if (field.control === "json" || field.control === "fixed") return null;
  switch (field.control) {
    case "boolean":
      return typeof v === "boolean" ? null : t("form_on_off");
    case "choice":
      return field.choices?.some((c) => equal(c, v))
        ? null
        : t("form_not_choice", { choices: (field.choices ?? []).map(choiceText).join(", ") });
    case "symbol":
      return Array.isArray(v) && v.length === 1 && typeof v[0] === "string"
        ? null
        : t("form_one_symbol");
    case "number": {
      if (field.choices?.some((c) => equal(c, v))) return null;
      if (typeof v !== "number" || !Number.isFinite(v)) return t("form_not_number");
      const r = field.range;
      if (!r) return null;
      if (r.integer && !Number.isInteger(v)) return t("form_whole");
      const low = r.min !== undefined && (r.minOpen ? v <= r.min : v < r.min);
      const high = r.max !== undefined && (r.maxOpen ? v >= r.max : v > r.max);
      return low || high ? t("form_range", { range: rangeText(r, t) ?? "" }) : null;
    }
  }
  return null;
}

/** What is wrong, by field key and `period.from`, `period.to` (AC-8); empty when Run may send.
 * Outside Backtest the `period.*` checks are left out (B3-live-launcher AC-11). */
export function problems(
  fields: Field[],
  values: Values,
  period: Period,
  t: Translate = tEn,
  mode: Mode = "backtest",
): Record<string, string> {
  const out: Record<string, string> = {};
  for (const field of fields) {
    if (!applies(field, values)) continue;
    // Live shows no Costs rows, so it checks none (B3-live-launcher AC-6).
    if (mode === "live" && field.group === "costs") continue;
    const p = problemOf(field, getPath(values, field.key), t);
    if (p) out[field.key] = p;
  }
  // The period is neither shown nor checked in Live and Signal (AC-4, AC-11).
  if (mode !== "backtest") return out;
  for (const edge of ["from", "to"] as const) {
    const day = period[edge];
    if (day === "") out[`period.${edge}`] = t("form_required");
    else if (!isDay(day)) out[`period.${edge}`] = t("form_not_day");
  }
  if (!out["period.from"] && !out["period.to"] && period.to < period.from)
    out["period.to"] = t("form_to_before_from");
  return out;
}

// --- The job --------------------------------------------------------------------------------

/** The config the form holds: `values` with the dataset choices; without a period. */
export const whole = (values: Values, datasets: string[]): Json =>
  datasets.length > 0 ? { ...values, datasets } : { ...values };

/** What differs from `base`: objects key by key, lists and other values whole, a key `values`
 * lacks as null (`B4-api` AC-17, D-6); null when nothing differs. */
export function overridesOf(base: Json, values: Json): Json | null {
  const out: Json = {};
  for (const [k, v] of Object.entries(values)) {
    if (v === undefined) continue;
    const b = base[k];
    if (isObject(v) && isObject(b)) {
      const inner = overridesOf(b, v);
      if (inner) out[k] = inner;
    } else if (!equal(v, b)) out[k] = structuredClone(v);
  }
  for (const [k, b] of Object.entries(base))
    if (b !== undefined && values[k] === undefined) out[k] = null;
  return Object.keys(out).length > 0 ? out : null;
}

/** `overrides` over `base` as the API merges them, a JSON merge patch (RFC 7386): objects key by
 * key, a null deletes its key (`B4-api` AC-17, D-6). */
export function mergeOverrides(base: Json, overrides: Json | null | undefined): Json {
  const out: Json = structuredClone(base);
  for (const [k, v] of Object.entries(overrides ?? {})) {
    const old = out[k];
    if (v === null) delete out[k];
    else if (isObject(v)) out[k] = mergeOverrides(isObject(old) ? old : {}, v);
    else out[k] = structuredClone(v);
  }
  return out;
}

/** The body of `POST /api/v1/jobs` for the form (AC-12, AC-13, AC-21). */
export function jobBody(
  origin: Origin,
  values: Values,
  period: Period,
  datasets: string[],
): JobBody {
  const config = whole(values, datasets);
  const days = { from: period.from, to: period.to };
  if (origin.kind === "defaults") return { config: { ...config, period: days }, ...days };
  const overrides = overridesOf(origin.base, config);
  const head =
    origin.kind === "config" ? { strategy: origin.strategy } : { rerun_of: origin.runId };
  return overrides ? { ...head, ...days, overrides } : { ...head, ...days };
}

/** `config` without its `costs` key when `drop`. */
function withoutCosts(config: Json, drop: boolean): Json {
  if (!drop) return config;
  const { costs: _costs, ...rest } = config;
  return rest;
}

/** The body of `POST /api/v1/live-runs` for the form, by `jobBody`'s rules but with no `from`, `to`
 * or `period` (B3-live-launcher AC-15, `B3-live-runner` D-5): `strategy` with the `overrides`
 * that differ from the config file, or the whole `config` for a form from a type's defaults. A
 * signal run always sends its signals (AC-9). Live sends no `costs` key in either (D-8). */
export function liveBody(origin: Origin, form: LaunchForm): LiveBody {
  const live = form.mode !== "signal";
  const config = withoutCosts(whole(form.values, form.datasets), live);
  const head = {
    mode: live ? ("live" as const) : ("signal" as const),
    signals: live ? form.signals : true,
  };
  if (origin.kind === "config") {
    const changed = overridesOf(origin.base, config);
    const overrides = changed && withoutCosts(changed, live);
    return overrides && Object.keys(overrides).length > 0
      ? { ...head, strategy: origin.strategy, overrides }
      : { ...head, strategy: origin.strategy };
  }
  return { ...head, config };
}

/** What the account read says about starting a run (B3-live-launcher AC-7, AC-8, AC-13): the
 * check row's text, and `refusal` when live mode would refuse the account. An unanswered read
 * refuses nothing; the start itself answers (6.1). */
export function accountCheck(
  account: MtAccount | undefined,
  failed: boolean,
  t: Translate = tEn,
): { text: string; refusal: string | null } {
  if (failed) return { text: t("check_unknown"), refusal: null };
  if (!account) return { text: t("check_loading"), refusal: null };
  if (account.trade_mode !== "demo") {
    const text = t("check_not_demo", { mode: account.trade_mode });
    return { text, refusal: text };
  }
  if (account.margin_mode !== "hedging") {
    const text = t("check_netting", { mode: account.margin_mode });
    return { text, refusal: text };
  }
  return { text: t("check_ok"), refusal: null };
}
