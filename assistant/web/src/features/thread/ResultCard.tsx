// A backtest's result card (`DESIGN.md` "Backtest result card"). Every value comes from the job
// answer or the run summary and shows as text; a null one is `—`. Times are in the trader's zone.

import { buttonVariants } from "#components/ui/button";
import { clockIn, offsetIn } from "#lib/time";
import { cn } from "#lib/utils";
import { useProfile } from "../../api/client";
import type { CardJob, CardPart, RunSummary } from "../../api/types";

const DASH = "—";
const MINUS = "−";

const orDash = <T,>(value: T | null | undefined, format: (v: T) => string): string =>
  value === null || value === undefined ? DASH : format(value);

const fixed = (v: number, digits: number) =>
  v.toLocaleString("en-US", { minimumFractionDigits: digits, maximumFractionDigits: digits });

/** -1, 0 or 1: the sign `v` shows once rounded to `digits`. */
const signOf = (v: number, digits: number) =>
  Number(Math.abs(v).toFixed(digits)) === 0 ? 0 : Math.sign(v);

/** With a real minus sign, and a plus when `plus` asks for one. */
function number(v: number, digits: number, plus = false): string {
  const sign = signOf(v, digits);
  const mark = sign < 0 ? MINUS : sign > 0 && plus ? "+" : "";
  return mark + fixed(Math.abs(v), digits);
}

/** `HH:MM` in the trader's zone (`A1-settings` AC-14); `—` until the profile is read. */
function useClock(): (iso: string) => string {
  const zone = useProfile().data?.time_zone;
  return (iso) => (zone ? clockIn(iso, zone) : DASH);
}

/** `YYYY-MM-DD HH:MM (UTC+02:00)` in the zone, at the offset of that moment. */
function dated(iso: string, zone: string): string {
  const offset = offsetIn(zone, new Date(iso));
  const minutes = Number(offset.slice(1, 3)) * 60 + Number(offset.slice(4, 6));
  const ahead = (offset.startsWith("+") ? minutes : -minutes) * 60_000;
  const day = new Date(Date.parse(iso) + ahead).toISOString().slice(0, 10);
  return `${day} ${clockIn(iso, zone)} (UTC${offset})`;
}

/** The period's months up to and including the `processed <YYYY-MM>` month, and all its months;
 * `null` for any other progress line (`B4-launcher` AC-38, as `backtester`'s job page does). */
function months({ progress, from, to }: CardJob): { done: number; total: number } | null {
  const line = /^processed (\d{4})-(\d{2})$/.exec(progress ?? "");
  const index = (year: string, month: string) => Number(year) * 12 + Number(month);
  const day = (date = "") => index(date.slice(0, 4), date.slice(5, 7));
  if (!line?.[1] || !line[2] || !from || !to || day(to) < day(from)) return null;
  const total = day(to) - day(from) + 1;
  const done = index(line[1], line[2]) - day(from) + 1;
  return { done: Math.min(Math.max(done, 0), total), total };
}

const isObject = (v: unknown): v is Record<string, unknown> =>
  typeof v === "object" && v !== null && !Array.isArray(v);

/** ` · <key> <value>` for each override; a parameter goes by its own name. */
function overridden(overrides: Record<string, unknown>, prefix = ""): string {
  return Object.entries(overrides)
    .map(([key, value]) => {
      const name = `${prefix}${key}`;
      if (isObject(value)) return overridden(value, `${name}.`);
      const shown = typeof value === "string" ? value : JSON.stringify(value);
      return ` · ${name.replace(/^params\./, "")} ${shown}`;
    })
    .join("");
}

const STATES = {
  queued: ["◌", "Queued", ""],
  running: ["◌", "Running", ""],
  done: ["✓", "Backtest done", ""],
  failed: ["✕", "Backtest failed", "text-error"],
  cancelled: ["■", "Backtest cancelled", "text-muted-foreground"],
} as const;

function Head({ job, summary }: Pick<CardPart, "job" | "summary">) {
  const clock = useClock();
  const status = job?.status ?? "done";
  const [glyph, words, colour] = STATES[status];
  const ran = job?.status === "running" ? months(job) : null;
  const ended = status !== "queued" && status !== "running";
  const at = job ? (ended ? job.finished_utc : job.created_utc) : summary?.created_utc;
  const named =
    summary?.type && summary.strategy !== "-"
      ? `${summary.type}/${summary.strategy}`
      : summary?.type;
  const symbol = summary?.symbol ?? job?.config?.instruments?.join(", ");
  const timeframes = (summary?.timeframes ?? job?.config?.timeframes)?.join(" + ");
  const from = job?.from ?? summary?.from;
  const to = job?.to ?? summary?.to;
  return (
    <div className="flex flex-col gap-1.5 px-4 pt-3 pb-2.5">
      <div className={`flex items-center gap-2 type-label ${colour}`}>
        <span aria-hidden="true">{glyph}</span>
        <span className="flex-1">
          {words}
          {ran && ` · ${Math.round((100 * ran.done) / ran.total)}%`}
        </span>
        <span className="type-caption text-muted-foreground">{orDash(at, clock)}</span>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <span className="min-w-0 font-mono font-medium wrap-anywhere" translate="no">
          {job?.strategy ?? named ?? DASH}
          {job?.overrides && overridden(job.overrides)}
        </span>
        {summary?.tier && (
          <span className="rounded-md border border-border-strong px-1.5 type-caption">
            {summary.tier}
          </span>
        )}
      </div>
      <p className="text-xs wrap-anywhere text-muted-foreground">
        {symbol ?? DASH} · {timeframes ?? DASH} · {from ?? DASH} → {to ?? DASH}
      </p>
    </div>
  );
}

function Stat({ label, value, sub }: { label: string; value: string; sub?: string }) {
  return (
    <div className="flex min-w-0 flex-col gap-0.5">
      <dt className="type-label text-muted-foreground">{label}</dt>
      <dd className={`type-stat ${sub !== undefined && value !== DASH ? "text-loss" : ""}`}>
        {value}
      </dd>
      {sub !== undefined && <dd className="type-caption text-muted-foreground">{sub}</dd>}
    </div>
  );
}

function Warning({ children }: { children: string }) {
  return (
    <p className="flex gap-2 rounded-md bg-warning-bg px-2.5 py-1.5 text-xs text-warning">
      <span aria-hidden="true">⚠</span>
      <span className="min-w-0 wrap-anywhere">{children}</span>
    </p>
  );
}

const NET_COLOURS = { [-1]: "text-loss", 0: "", 1: "text-profit" } as Record<number, string>;

function Figures({ summary, reused }: { summary: RunSummary | null; reused: boolean }) {
  const zone = useProfile().data?.time_zone;
  const metrics = summary?.metrics ?? {};
  const net = metrics.net_usd;
  const warnings = summary?.warnings ?? 0;
  return (
    <>
      <div className="flex flex-col gap-0.5">
        <span className="type-label text-muted-foreground">Net P&L, USD</span>
        <span className={`type-page-title ${NET_COLOURS[signOf(net ?? 0, 2)]}`}>
          {orDash(net, (v) => number(v, 2, true))}
        </span>
      </div>
      <dl className="grid grid-cols-3 gap-x-3 gap-y-2.5 md:grid-cols-5">
        <Stat label="Trades" value={orDash(metrics.trades, (v) => fixed(v, 0))} />
        <Stat label="Win rate" value={orDash(metrics.win_rate, (v) => `${fixed(v * 100, 1)}%`)} />
        <Stat label="Profit factor" value={orDash(metrics.profit_factor, (v) => number(v, 2))} />
        <Stat label="Avg R" value={orDash(metrics.avg_r, (v) => `${number(v, 2)}R`)} />
        <Stat
          label="Max DD"
          value={orDash(metrics.max_drawdown_pct, (v) => `${number(-v, 1)}%`)}
          sub={orDash(metrics.max_drawdown_usd, (v) => `${number(-v, 2)} USD`)}
        />
      </dl>
      {warnings > 0 && (
        <Warning>
          {warnings === 1
            ? "1 warning. See it in the run’s Log."
            : `${warnings} warnings. See them in the run’s Log.`}
        </Warning>
      )}
      {reused && summary?.created_utc && zone && (
        <p className="rounded-md border bg-surface-2 px-2.5 py-1.5 text-xs">
          Same inputs as the run of {dated(summary.created_utc, zone)}, so it opened that run
          instead of running again.
        </p>
      )}
    </>
  );
}

/** A queued or running job: its progress as the reply ended. */
function Waiting({ job, readAt }: { job: CardJob; readAt: string | null }) {
  const clock = useClock();
  const ran = job.status === "running" ? months(job) : null;
  const percent = ran ? Math.round((100 * ran.done) / ran.total) : null;
  const line =
    job.status === "queued"
      ? "Waiting to start"
      : ran
        ? `${ran.done} of ${ran.total} months simulated`
        : job.progress;
  return (
    <>
      {percent !== null && (
        <div
          role="progressbar"
          aria-label="Backtest progress"
          aria-valuenow={percent}
          aria-valuemin={0}
          aria-valuemax={100}
          className="h-1 overflow-hidden rounded-md bg-surface-2"
        >
          <div className="h-1 bg-foreground" style={{ width: `${percent}%` }} />
        </div>
      )}
      <p className="text-xs wrap-anywhere text-muted-foreground">
        {line ? `${line} · updated` : "Updated"} {orDash(readAt, clock)}. Results appear in this
        chat when it finishes.
      </p>
    </>
  );
}

function Body({ card }: { card: CardPart }) {
  const { job, summary, summary_error: unread } = card;
  if (job?.status === "queued" || job?.status === "running")
    return <Waiting job={job} readAt={card.read_at} />;
  if (job?.status === "failed")
    return (
      <p className="flex gap-2 rounded-md bg-error-bg px-2.5 py-1.5 text-xs text-error">
        <span aria-hidden="true">✕</span>
        <span className="min-w-0 wrap-anywhere">
          {job.error ?? DASH} <span className="font-mono">{job.error_code ?? DASH}</span>
        </span>
      </p>
    );
  if (job?.status === "cancelled")
    return (
      <p className="text-xs text-muted-foreground">
        Cancelled before it finished, so it has no figures and no run to open.
      </p>
    );
  if (unread) {
    const status = unread.status === null ? "" : ` · HTTP ${unread.status}`;
    return (
      <Warning>
        {`Could not read the run’s figures: ${unread.reason}${status}. Open the run to see them.`}
      </Warning>
    );
  }
  return <Figures summary={summary} reused={job?.reused === true} />;
}

export function ResultCard({ card }: { card: CardPart }) {
  const { job, summary } = card;
  const runId = job ? (job.status === "done" ? job.run_id : null) : summary?.run_id;
  const noRun = job?.status === "failed" || job?.status === "cancelled";
  const link = noRun ? null : (job?.link ?? summary?.link);
  return (
    <article
      aria-label="Backtest result"
      className="flex w-full max-w-[560px] flex-col rounded-md border border-border-strong bg-surface"
    >
      <Head job={job} summary={summary} />
      <div className="flex flex-col gap-3 border-t px-4 py-3">
        <Body card={card} />
      </div>
      <div className="flex flex-wrap items-center gap-3 border-t py-2 pr-2 pl-4">
        <span
          className="min-w-0 flex-1 font-mono type-caption wrap-anywhere text-muted-foreground"
          translate="no"
        >
          {runId ? `run ${runId}` : `job ${job?.job_id ?? card.key}`}
        </span>
        {link && (
          <a
            href={link}
            target="_blank"
            rel="noreferrer"
            className={cn(
              buttonVariants({ variant: "outline" }),
              "h-8 border-border-strong bg-surface px-3 max-md:h-11",
            )}
          >
            Open run ›
          </a>
        )}
      </div>
    </article>
  );
}
