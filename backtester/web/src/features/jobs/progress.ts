import type { Job } from "@/api/queries";

const PROCESSED = /^processed (\d{4})-(\d{2})$/;

const monthIndex = (year: number, month: number) => year * 12 + (month - 1);

const dayMonth = (day: string) => {
  const [y, m] = day.split("-").map(Number);
  return y !== undefined && m !== undefined && Number.isInteger(y) && Number.isInteger(m)
    ? monthIndex(y, m)
    : null;
};

/** The period's months up to and including the `processed <YYYY-MM>` month, and all its months;
 * null for any other progress line or a bad period. */
export function months(
  progress: string | null,
  from: string,
  to: string,
): { done: number; total: number } | null {
  const m = progress === null ? null : PROCESSED.exec(progress);
  const first = dayMonth(from);
  const last = dayMonth(to);
  if (!m || first === null || last === null || last < first) return null;
  const total = last - first + 1;
  const done = monthIndex(Number(m[1]), Number(m[2])) - first + 1;
  return { done: Math.min(Math.max(done, 0), total), total };
}

/** The percentage a `processed <YYYY-MM>` line stands for in the period `from`..`to`, rounded to
 * a whole number; null for any other line (B4-launcher AC-38). */
export function percent(progress: string | null, from: string, to: string): number | null {
  const m = months(progress, from, to);
  return m === null ? null : Math.round((100 * m.done) / m.total);
}

const created = (job: Pick<Job, "created_utc">) => Date.parse(job.created_utc);

/** How many of the `queued` jobs were created before `job`, itself left out (AC-37). Times are
 * compared parsed: stored texts with and without milliseconds don't sort as times. */
export function queuePosition(
  job: Pick<Job, "job_id" | "created_utc">,
  queued: readonly Pick<Job, "job_id" | "created_utc">[],
): number {
  const at = created(job);
  return queued.filter((q) => q.job_id !== job.job_id && created(q) < at).length;
}

/** Newest first, by the parsed created time. */
export function newestFirst<T extends Pick<Job, "created_utc">>(jobs: readonly T[]): T[] {
  return [...jobs].sort((a, b) => created(b) - created(a));
}

const isObject = (v: unknown): v is Record<string, unknown> =>
  typeof v === "object" && v !== null && !Array.isArray(v);

/** The dotted keys an `overrides` object sets: objects by key, lists and other values whole. */
export function editedKeys(overrides: Record<string, unknown> | null, prefix = ""): string[] {
  if (!overrides) return [];
  return Object.entries(overrides).flatMap(([k, v]) =>
    isObject(v) && Object.keys(v).length > 0 ? editedKeys(v, `${prefix}${k}.`) : [`${prefix}${k}`],
  );
}

// C0 and C1 control characters but newline and tab, which a multi-line error keeps.
// biome-ignore lint/suspicious/noControlCharactersInRegex: matching them is the point.
const CONTROL = /[\u0000-\u0008\u000b-\u001f\u007f-\u009f]/g;

/** `text` with each control character but newline and tab written as `\uXXXX` (9.4). */
export const escapeControls = (text: string) =>
  text.replace(CONTROL, (c) => `\\u${c.charCodeAt(0).toString(16).padStart(4, "0")}`);

/** The body that sends `job`'s request again with `accept_short_history` true (AC-42): the same
 * strategy, config or run, overrides, period and seed. */
export function resend(job: Job): Record<string, unknown> {
  // A job from a whole config has no overrides: the API refuses them beside `config`.
  const head: Record<string, unknown> =
    job.rerun_of !== null
      ? { rerun_of: job.rerun_of }
      : job.strategy.includes("/")
        ? { strategy: job.strategy }
        : { config: job.config };
  const overrides = "config" in head || !job.overrides ? {} : { overrides: job.overrides };
  return {
    ...head,
    ...overrides,
    from: job.from,
    to: job.to,
    seed: job.seed,
    accept_short_history: true,
  };
}
