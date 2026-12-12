import { Link } from "react-router";
import type { Run, Strategies } from "@/api/queries";
import { Badge } from "@/components/ui/badge";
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
        <div className="ml-auto">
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
