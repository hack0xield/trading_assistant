// The Launch form's model (B4-launcher AC-2–AC-8, AC-12, AC-13, AC-21, AC-26): fields read from a
// type's config JSON Schema, the values the form starts from, its checks and the job it sends.
// The API's 422 stays the final word (plan 1.5); these checks only keep Run from sending what the
// schema plainly refuses.

import type { MtAccount } from "@/api/queries";
import type { components } from "@/api/schema";
import {
  applies,
  equal,
  type Field,
  fieldsOf,
  getPath,
  isObject,
  type Json,
  problemOf,
  setPath,
} from "@/lib/fields";
import { type Translate, tEn } from "@/lib/i18n";

// The field model moved to `lib/fields` so the replay dialog can share it with Launch.
export * from "@/lib/fields";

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
