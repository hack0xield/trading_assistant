import type { Run, Trade } from "@/api/queries";
import {
  DASH,
  gapLength,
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

/** What a `running` live or signal run adds to the stats (B3-live-view AC-18, AC-19). */
export type LiveStats = {
  position: Run["position"];
  /** A running hedging run's positions together; null while flat and for other runs (B1-independent-positions D-10). */
  openPositions?: Run["open_positions"];
  /** The instrument's price digits. */
  digits: number;
  /** Whole minutes since the run started. */
  runningMinutes: number;
};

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

function LiveTrades({ metrics, live }: { metrics: Metrics; live: LiveStats }) {
  const t = useT();
  const many = live.openPositions;
  if (many) {
    return <>{t("stat_trades_open_n", { closed: metrics.trades, n: many.count })}</>;
  }
  return (
    <>{t(live.position ? "stat_trades_open" : "stat_trades_closed", { closed: metrics.trades })}</>
  );
}

/** `+12.40 USD ▲ Long 0.5 at 1.04123`, or `— Flat` (AC-18). The sign is in the text. */
function OpenPnl({ live }: { live: LiveStats }) {
  const t = useT();
  const p = live.position;
  const many = live.openPositions;
  if (many) {
    return (
      <>
        <span className={tone(many.floating_usd)}>{signedUsd(many.floating_usd)}</span>{" "}
        <Unit>USD</Unit> <Unit>{t("stat_n_open", { n: many.count })}</Unit>
      </>
    );
  }
  if (!p) {
    return (
      <>
        {DASH} <Unit>{t("stat_flat")}</Unit>
      </>
    );
  }
  return (
    <>
      <span className={tone(p.floating_usd)}>{signedUsd(p.floating_usd)}</span> <Unit>USD</Unit>{" "}
      <Unit>
        {t(p.side === "long" ? "long" : "short")} {p.volume}{" "}
        {t("stat_at_price", { price: p.price.toFixed(live.digits) })}
      </Unit>
    </>
  );
}

function RunningFor({ live }: { live: LiveStats }) {
  return <>{gapLength(live.runningMinutes)}</>;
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

/** Max open positions and Peak open risk, after the AC-17 stats; only where the run holds them
 * (B1-independent-positions AC-32). */
function PositionStats({ metrics }: { metrics: Metrics }) {
  if (metrics.max_open_positions == null) return null;
  const peak = metrics.peak_open_risk_usd;
  return (
    <>
      <Stat label="stat_max_open_positions">{metrics.max_open_positions}</Stat>
      <Stat label="stat_peak_open_risk">
        {peak == null ? (
          DASH
        ) : (
          <>
            {plain2(peak)} <Unit>USD</Unit>
          </>
        )}
      </Stat>
    </>
  );
}

const lossTone = (metrics: Metrics) => tone(-metrics.max_drawdown_usd);

/** The key stats of a run: one row on desktop, the Net P&L headline on a phone (AC-17, AC-35).
 * Every value is the API's own; a missing one is `—`. */
export function KeyStats({
  metrics,
  trades,
  live,
}: {
  metrics: Metrics;
  trades: Trade[] | undefined;
  live?: LiveStats;
}) {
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
            {t(live ? "stat_net_pnl_closed" : "stat_net_pnl")}
          </span>
          <span className={cn("text-xl font-semibold tabular-nums", netTone)}>
            {netUsd(metrics)}
          </span>
        </div>
        {live && (
          <Stat label="stat_open_pnl">
            <OpenPnl live={live} />
          </Stat>
        )}
        <Stat label="stat_net_points">{signedPoints(metrics.net_points)}</Stat>
        <Stat label="stat_trades">
          {live ? (
            <LiveTrades metrics={metrics} live={live} />
          ) : (
            <TradeCount metrics={metrics} trades={trades} />
          )}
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
        <PositionStats metrics={metrics} />
        {live && (
          <Stat label="stat_running_for">
            <RunningFor live={live} />
          </Stat>
        )}
      </section>
      <section data-testid="stats-headline" className="flex flex-col gap-0.5 md:hidden">
        <span className="text-xs text-muted-foreground">
          {t(live ? "stat_net_pnl_closed" : "stat_net_pnl")}
        </span>
        <span className={cn("text-xl font-semibold tabular-nums", netTone)}>{netUsd(metrics)}</span>
        <span className="text-xs text-muted-foreground tabular-nums">
          {signedPoints(metrics.net_points)} {t("stat_points_word")} · {metrics.trades}{" "}
          {t("stat_trades_word")}
        </span>
        {live && (
          <span className="text-sm tabular-nums">
            <span className="text-xs text-muted-foreground">{t("stat_open_pnl")}: </span>
            <OpenPnl live={live} />
          </span>
        )}
      </section>
    </>
  );
}

/** The phone's Statistics grid: the other stats of AC-17 and the final balance (AC-35). */
export function StatsGrid({
  metrics,
  trades,
  live,
}: {
  metrics: Metrics;
  trades: Trade[] | undefined;
  live?: LiveStats;
}) {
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
          {live ? (
            <LiveTrades metrics={metrics} live={live} />
          ) : (
            <TradeCount metrics={metrics} trades={trades} />
          )}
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
        <PositionStats metrics={metrics} />
        <Stat label="stat_final_balance">
          {plain2(metrics.final_balance)} <Unit>USD</Unit>
        </Stat>
        {live && (
          <Stat label="stat_running_for">
            <RunningFor live={live} />
          </Stat>
        )}
      </div>
    </section>
  );
}
