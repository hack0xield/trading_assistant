import type { Run, Trade } from "@/api/queries";
import {
  DASH,
  orDash,
  pct,
  plain2,
  signedPct,
  signedPoints,
  signedR,
  signedUsd,
  signOf,
} from "@/lib/format";
import { type Key, useT } from "@/lib/i18n";
import { cn } from "@/lib/utils";

type Metrics = Run["metrics"];

/** Profit and loss colour, with the sign in the text, so colour is never alone (AC-17). */
const tone = (v: number | null | undefined) => {
  const s = v == null ? 0 : signOf(v);
  return s > 0 ? "text-profit" : s < 0 ? "text-loss" : "";
};

function Stat({
  label,
  className,
  children,
}: {
  label: Key;
  className?: string;
  children: React.ReactNode;
}) {
  const t = useT();
  return (
    <div className="flex min-w-0 flex-col gap-0.5">
      <span data-label className="text-xs text-muted-foreground">
        {t(label)}
      </span>
      <span className={cn("text-sm font-medium tabular-nums break-words", className)}>
        {children}
      </span>
    </div>
  );
}

function Unit({ children }: { children: React.ReactNode }) {
  return <span className="text-xs font-normal text-muted-foreground">{children}</span>;
}

/** `42 19 ▲ · 23 ▼`; the split is counted from the trades the chart loaded (plan 1.7). */
function TradeCount({ metrics, trades }: { metrics: Metrics; trades: Trade[] | undefined }) {
  const long = trades?.filter((x) => x.direction === "long").length;
  return (
    <>
      {metrics.trades}
      {trades && long !== undefined && (
        <Unit>
          {" "}
          {long} ▲ · {trades.length - long} ▼
        </Unit>
      )}
    </>
  );
}

function netUsd(metrics: Metrics) {
  return (
    <>
      {signedUsd(metrics.net_usd)} <Unit>USD</Unit>
    </>
  );
}

function drawdown(metrics: Metrics) {
  // Stored as positive amounts; shown as the drop they are.
  return (
    <>
      {signedUsd(-metrics.max_drawdown_usd)} <Unit>USD</Unit>
      {metrics.max_drawdown_pct != null && <Unit> · {signedPct(-metrics.max_drawdown_pct)}</Unit>}
    </>
  );
}

function worstDay(metrics: Metrics) {
  const day = metrics.worst_day;
  if (!day) return DASH;
  return (
    <>
      {signedUsd(day.usd)} <Unit>USD · {day.day}</Unit>
    </>
  );
}

const lossTone = (metrics: Metrics) => tone(-metrics.max_drawdown_usd);

/** The key stats of a run: one row on desktop, the Net P&L headline on a phone (AC-17, AC-35).
 * Every value is the API's own; a missing one is `—`. */
export function KeyStats({ metrics, trades }: { metrics: Metrics; trades: Trade[] | undefined }) {
  const t = useT();
  const netTone = tone(metrics.net_usd);
  return (
    <>
      <section
        data-testid="stats-row"
        aria-label={t("stats_title")}
        className="hidden flex-wrap items-end gap-x-6 gap-y-2 md:flex"
      >
        <div className="flex flex-col gap-0.5 border-r pr-6">
          <span data-label className="text-xs text-muted-foreground">
            {t("stat_net_pnl")}
          </span>
          <span className={cn("text-xl font-semibold tabular-nums", netTone)}>
            {netUsd(metrics)}
          </span>
        </div>
        <Stat label="stat_net_points">{signedPoints(metrics.net_points)}</Stat>
        <Stat label="stat_trades">
          <TradeCount metrics={metrics} trades={trades} />
        </Stat>
        <Stat label="stat_win_rate">{orDash(metrics.win_rate, (v) => pct(v * 100))}</Stat>
        <Stat label="stat_avg_r">{orDash(metrics.avg_r, signedR)}</Stat>
        <Stat label="stat_profit_factor">{orDash(metrics.profit_factor, plain2)}</Stat>
        <Stat label="stat_expectancy" className={tone(metrics.expectancy_usd)}>
          {orDash(metrics.expectancy_usd, (v) => (
            <>
              {signedUsd(v)} <Unit>USD</Unit>
            </>
          ))}
        </Stat>
        <Stat label="stat_max_drawdown" className={lossTone(metrics)}>
          {drawdown(metrics)}
        </Stat>
        <Stat label="stat_max_losses">{orDash(metrics.max_consecutive_losses, String)}</Stat>
        <Stat label="stat_worst_day" className={tone(metrics.worst_day?.usd)}>
          {worstDay(metrics)}
        </Stat>
      </section>
      <section data-testid="stats-headline" className="flex flex-col gap-0.5 md:hidden">
        <span className="text-xs text-muted-foreground">{t("stat_net_pnl")}</span>
        <span className={cn("text-xl font-semibold tabular-nums", netTone)}>{netUsd(metrics)}</span>
        <span className="text-xs text-muted-foreground tabular-nums">
          {signedPoints(metrics.net_points)} {t("stat_points_word")} · {metrics.trades}{" "}
          {t("stat_trades_word")}
        </span>
      </section>
    </>
  );
}

/** The phone's Statistics grid: the other stats of AC-17 and the final balance (AC-35). */
export function StatsGrid({ metrics, trades }: { metrics: Metrics; trades: Trade[] | undefined }) {
  const t = useT();
  return (
    <section
      data-testid="stats-grid"
      aria-labelledby="stats-title"
      className="flex flex-col gap-3 px-4 py-3 md:hidden"
    >
      <h2 id="stats-title" className="text-base font-semibold">
        {t("stats_title")}
      </h2>
      <div className="grid grid-cols-2 gap-x-4 gap-y-3">
        <Stat label="stat_net_points">{signedPoints(metrics.net_points)}</Stat>
        <Stat label="stat_trades">
          <TradeCount metrics={metrics} trades={trades} />
        </Stat>
        <Stat label="stat_win_rate">{orDash(metrics.win_rate, (v) => pct(v * 100))}</Stat>
        <Stat label="stat_avg_r">{orDash(metrics.avg_r, signedR)}</Stat>
        <Stat label="stat_profit_factor">{orDash(metrics.profit_factor, plain2)}</Stat>
        <Stat label="stat_expectancy" className={tone(metrics.expectancy_usd)}>
          {orDash(metrics.expectancy_usd, (v) => (
            <>
              {signedUsd(v)} <Unit>USD</Unit>
            </>
          ))}
        </Stat>
        <Stat label="stat_max_drawdown" className={lossTone(metrics)}>
          {drawdown(metrics)}
        </Stat>
        <Stat label="stat_max_losses">{orDash(metrics.max_consecutive_losses, String)}</Stat>
        <Stat label="stat_worst_day" className={tone(metrics.worst_day?.usd)}>
          {worstDay(metrics)}
        </Stat>
        <Stat label="stat_final_balance">
          {plain2(metrics.final_balance)} <Unit>USD</Unit>
        </Stat>
      </div>
    </section>
  );
}
