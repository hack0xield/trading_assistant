import { Link } from "react-router";
import { type Run, type Strategies, useAccess } from "@/api/queries";
import { SaveConfigDialog } from "@/components/SaveConfigDialog";
import { Badge } from "@/components/ui/badge";
import { buttonVariants } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { useT } from "@/lib/i18n";
import { formatLocal, isoSeconds, nextDay } from "@/lib/time";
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

/** Rerun opens Launch filled from the run, and Save as config… stores its config and period; only
 * where the API allows writes (B4-launcher AC-20, AC-29, AC-46). */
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
        config={record.config}
        period={{ from: record.period.from, to: record.period.to }}
        runId={record.run_id ?? undefined}
        from={record.strategy.name || "-"}
      />
    </>
  );
}

type Props = {
  run: Run;
  zone: string;
  /** The strategy list; the tier badge waits for it (AC-26). */
  strategies: { data?: Strategies; isPending: boolean };
};

/** Breadcrumb, title with tier and status, and the meta line (AC-26). */
export function RunHeader({ run, zone, strategies }: Props) {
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
        <span className="text-sm">{t("status_completed")}</span>
        <div className="ml-auto flex flex-wrap gap-2">
          <RunActions record={record} />
          <DeleteRun record={record} />
        </div>
      </div>
      <div className="flex flex-wrap gap-x-4 gap-y-0.5 text-xs text-muted-foreground tabular-nums">
        <span>{t("meta_backtest", { timeframe: timeframes })}</span>
        <span>
          {period.from} 00:00 {t("server_word")} – {nextDay(period.to)} 00:00 {t("server_word")}
        </span>
        <span>
          {formatLocal(isoSeconds(period.start_utc), zone)} –{" "}
          {formatLocal(isoSeconds(period.end_utc), zone)}
        </span>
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
