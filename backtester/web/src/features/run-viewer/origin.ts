import type { components } from "@/api/schema";

export type Origin = components["schemas"]["RunOriginOut"];
export type Days = { from: string; to: string };
type Json = Record<string, unknown>;

/** A leaf of a config: any value but an object, and an empty object; a list is one leaf. */
const isBranch = (v: unknown): v is Json =>
  typeof v === "object" && v !== null && !Array.isArray(v) && Object.keys(v).length > 0;

/** The top-level fields of a run config in the order the config declares them. `record.json` is
 * stored with sorted keys, so its own order would put `params` first and `type` last. */
const FIELDS = [
  "type",
  "instruments",
  "timeframes",
  "costs",
  "params",
  "risk",
  "account",
  "period",
  "datasets",
];
const rank = (k: string) => {
  const i = FIELDS.indexOf(k);
  return i < 0 ? FIELDS.length : i;
};

/** Every leaf of `config` as a dotted path, the top-level keys in config order (unknown ones
 * after, in the record's order), nested keys in the record's order, without the top-level `period`
 * (run-origin-2026-12-13 AC-13, fixes-2026-12-13 AC-12). */
export function leafRows(config: Json): { key: string; value: unknown }[] {
  const out: { key: string; value: unknown }[] = [];
  const walk = (prefix: string, node: Json) => {
    const entries = Object.entries(node);
    if (!prefix) entries.sort(([a], [b]) => rank(a) - rank(b));
    for (const [k, v] of entries) {
      const key = prefix ? `${prefix}.${k}` : k;
      if (!prefix && k === "period") continue;
      if (isBranch(v)) walk(key, v);
      else out.push({ key, value: v });
    }
  };
  walk("", config);
  return out;
}

function same(a: unknown, b: unknown): boolean {
  if (a === b) return true;
  if (Array.isArray(a) && Array.isArray(b)) {
    return a.length === b.length && a.every((x, i) => same(x, b[i]));
  }
  if (typeof a === "object" && typeof b === "object" && a !== null && b !== null) {
    const x = a as Json;
    const y = b as Json;
    const keys = Object.keys(x);
    return keys.length === Object.keys(y).length && keys.every((k) => k in y && same(x[k], y[k]));
  }
  return false;
}

export type Line = {
  key: string;
  /** The base's value; `undefined` when the base has none (shown `—`). */
  base: unknown;
  /** The run's value; `undefined` when the run has none. */
  run: unknown;
  /** The base's value is the type's default: its config did not set the key (AC-7). */
  baseIsDefault: boolean;
};

export type Changes = {
  lines: Line[];
  /** The period line (AC-8): the base's period, `null` when it has none, and the run's. */
  period: { base: Days | null; run: Days } | null;
};

/** What the run changed from its recorded base: one line per leaf key whose value differs, then the
 * period line when the periods differ or the base has none (AC-6–AC-8). The base's side is the
 * recorded resolved values, so the lines stay true while the config changes. */
export function changedLines(origin: Origin, config: Json, period: Days): Changes {
  const base = new Map(leafRows(origin.config ?? {}).map((r) => [r.key, r.value]));
  const run = new Map(leafRows(config).map((r) => [r.key, r.value]));
  const set = new Set(origin.set);
  const keys = [...run.keys(), ...[...base.keys()].filter((k) => !run.has(k))];
  const lines: Line[] = [];
  for (const key of keys) {
    const b = base.get(key);
    const r = run.get(key);
    if (base.has(key) && run.has(key) && same(b, r)) continue;
    lines.push({
      key,
      base: b,
      run: r,
      baseIsDefault: base.has(key) && !set.has(key),
    });
  }
  const own = origin.period;
  const differs = own === null || own.from !== period.from || own.to !== period.to;
  return {
    lines,
    period: differs
      ? { base: own === null ? null : { from: own.from, to: own.to }, run: period }
      : null,
  };
}
