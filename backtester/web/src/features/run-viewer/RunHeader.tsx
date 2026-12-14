import { Link } from "react-router";
import type { Connection, RunStream } from "@/api/live";
import { type Run, type Strategies, useAccess, useStopRun } from "@/api/queries";
import { SaveConfigDialog } from "@/components/SaveConfigDialog";
import { StopRunDialog } from "@/components/StopRunDialog";
import { Badge } from "@/components/ui/badge";
import { buttonVariants } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { useT } from "@/lib/i18n";
import { runConfig } from "@/lib/runConfig";
import { formatLocal, isoSeconds, localParts, nextDay } from "@/lib/time";
import { DeleteRun } from "./DeleteRun";

type Tier = Strategies["types"][number]["strategies"][number];

function TierBadge({ tier }: { tier: Tier }) {
  const t = useT();
  if (tier.tier === "popular") return <Badge>{t("tier_popular", { n: tier.runs })}</Badge>;
  if (tier.tier === "rare") {
    return <Badge variant="outline">{t("tier_rare", { n: tier.runs })}</Badge>;
  }
  return (
    <Badge variant="outline" className="text-muted-foreground">
      {tier.tier === "untested" ? t("tier_untested") : tier.tier}
    </Badge>
  );
}

const link = (type: string, name?: string) =>
  `/strategies/${encodeURIComponent(type)}${name === undefined ? "" : `/${encodeURIComponent(name || "-")}`}`;

/** Rerun opens Launch filled from the run, and Save as config… stores its config and period, a
 * live run's with the bar Costs (B3-live-launcher AC-56); only where the API allows writes
 * (B4-launcher AC-20, AC-29, AC-46). */
function RunActions({ record }: { record: Run["record"] }) {
  const t = useT();
  const access = useAccess();
  if (access.data !== true) return null;
  return (
    <>
      <Link
        to={`/launch?rerun=${encodeURIComponent(record.run_id)}`}
        className={buttonVariants({ variant: "outline", className: "max-md:h-11" })}
      >
        {t("rerun_button")}
      </Link>
      <SaveConfigDialog
        type={record.strategy.type}
        config={runConfig(record)}
        period={{ from: record.period.from, to: record.period.to }}
        runId={record.run_id ?? undefined}
      />
    </>
  );
}

/** What the update stream says about a live or signal run (B3-live-view AC-9–AC-14). */
export type LiveState = {
  connection: Connection;
  state: RunStream | null;
  /** The last update the page received, or the page load before the first (AC-10). */
  updatedAt: Date;
};

const clock = (at: Date, zone: string) =>
  new Intl.DateTimeFormat("en-GB", {
    timeZone: zone,
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hourCycle: "h23",
  }).format(at);

/** The stop request the page knows: the stream's, else the run's, which a 202 sets at once
 * (B3-live-launcher AC-33). */
const stopRequested = (run: Run, live: LiveState) =>
  (live.state ? (live.state.stop_requested ?? run.stop_requested) : run.stop_requested) ?? null;

/** Stop… for a running live or signal run with no stop request, where writes are allowed
 * (AC-25, AC-43). */
function StopRun({ run, live }: { run: Run; live: LiveState }) {
  const access = useAccess();
  const stop = useStopRun(run.record.run_id);
  const { record } = run;
  const running = !live.state || live.state.status === "running";
  if (access.data !== true || !running || stopRequested(run, live)) return null;
  if (record.status !== "running" || (record.mode !== "live" && record.mode !== "signal")) {
    return null;
  }
  return (
    <StopRunDialog
      strategy={record.strategy.name || record.strategy.type}
      mode={record.mode}
      stop={stop}
      className="max-md:h-11"
    />
  );
}

/** The status of a live or signal run, in a polite live region: a screen reader hears the state,
 * not each `updated` time (spec 7.3). A glyph carries every state, never colour alone. */
function LiveStatus({ run, live, zone }: { run: Run; live: LiveState; zone: string }) {
  const t = useT();
  const { record } = run;
  const status =
    live.state && live.state.status !== "running"
      ? live.state.status
      : (record.status ?? "running");
  if (status === "stopped") return <StatusText text={t("status_stopped")} />;
  if (status === "failed") return <StatusText text={t("status_failed")} className="text-error" />;
  if (status === "done") return <StatusText text={t("status_completed")} />;
  if (live.connection === "reconnecting") {
    return <StatusText text={t("status_reconnecting")} className="text-warning" />;
  }
  if (stopRequested(run, live)) return <StatusText text={t("status_stopping")} />;
  const since = (live.state ?? run).terminal_off_since;
  if (since) {
    const time = localParts(isoSeconds(since), zone).time;
    return <StatusText text={t("status_terminal_off", { time })} className="text-warning" />;
  }
  const word = t(record.mode === "signal" ? "status_signal" : "status_live");
  return (
    <span className="text-sm" data-testid="run-status">
      <span role="status" aria-live="polite">
        {word}
      </span>
      <span> · {t("status_updated", { time: clock(live.updatedAt, zone) })}</span>
    </span>
  );
}

function StatusText({ text, className }: { text: string; className?: string }) {
  return (
    <span
      role="status"
      aria-live="polite"
      data-testid="run-status"
      className={`text-sm ${className ?? ""}`}
    >
      {text}
    </span>
  );
}

type Props = {
  run: Run;
  /** Set for a live or signal run that is `running` on the page. */
  live?: LiveState;
  zone: string;
  /** The strategy list; the tier badge waits for it (AC-26). */
  strategies: { data?: Strategies; isPending: boolean };
};

/** Breadcrumb, title with tier and status, and the meta line (AC-26). */
export function RunHeader({ run, zone, strategies, live }: Props) {
  const t = useT();
  const { record } = run;
  const { period, strategy } = record;
  // The API names the empty strategy name `-` (AC-1).
  const name = strategy.name === "" ? "-" : strategy.name;
  const timeframes = record.timeframes?.length
    ? record.timeframes.map((x) => x.timeframe).join(", ")
    : record.timeframe;
  const tier = strategies.data?.types
    .find((x) => x.type === strategy.type)
    ?.strategies.find((s) => s.name === name);
  const mode = record.mode === "live" || record.mode === "signal" ? record.mode : null;
  const created = formatLocal(isoSeconds(record.created_utc), zone);
  return (
    <header className="flex flex-col gap-1">
      <nav aria-label={t("breadcrumb")} translate="no" className="text-xs text-muted-foreground">
        <Link to="/strategies" className="hover:underline">
          {t("nav_runs")}
        </Link>
        {" / "}
        <Link to={link(strategy.type)} className="hover:underline">
          {strategy.type}
        </Link>
        {name != null && (
          <>
            {" / "}
            <Link to={link(strategy.type, name)} className="hover:underline">
              {name}
            </Link>
          </>
        )}
      </nav>
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <h1 translate="no" className="text-base font-semibold break-words max-md:text-lg">
          {strategy.type} v{strategy.version} · {record.instrument.symbol}
          {name != null && ` · ${name}`}
        </h1>
        {tier ? (
          <TierBadge tier={tier} />
        ) : (
          strategies.isPending && <Skeleton className="h-5 w-16" />
        )}
        {mode && live ? (
          <LiveStatus run={run} live={live} zone={zone} />
        ) : mode ? (
          <StatusText
            text={t(
              record.status === "failed"
                ? "status_failed"
                : record.status === "stopped"
                  ? "status_stopped"
                  : "status_completed",
            )}
            className={record.status === "failed" ? "text-error" : ""}
          />
        ) : (
          <span className="text-sm">{t("status_completed")}</span>
        )}
        <div className="ml-auto flex flex-wrap gap-2">
          {mode && live && <StopRun run={run} live={live} />}
          <RunActions record={record} />
          <DeleteRun record={record} />
        </div>
      </div>
      <div className="flex flex-wrap gap-x-4 gap-y-0.5 text-xs text-muted-foreground tabular-nums">
        <span>{t(mode ? `meta_${mode}` : "meta_backtest", { timeframe: timeframes })}</span>
        {mode ? (
          <span>
            {t("meta_started", {
              time: formatLocal(isoSeconds(record.live?.started_utc ?? period.start_utc), zone),
            })}
          </span>
        ) : (
          <>
            <span>
              {period.from} 00:00 {t("server_word")} – {nextDay(period.to)} 00:00 {t("server_word")}
            </span>
            <span>
              {formatLocal(isoSeconds(period.start_utc), zone)} –{" "}
              {formatLocal(isoSeconds(period.end_utc), zone)}
            </span>
          </>
        )}
        <span>{t("times_in", { zone })}</span>
        <span>
          {t("meta_run")} <code className="font-mono text-foreground">{record.run_id}</code>
        </span>
        <span>
          {record.requester
            ? t("meta_requested", { requester: record.requester, created })
            : created}
        </span>
      </div>
    </header>
  );
}
