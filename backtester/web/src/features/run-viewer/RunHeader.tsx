import type { Run } from "@/api/queries";
import { formatLocal, isoSeconds, nextDay } from "@/lib/time";

/** Strategy, symbol, timeframe, the zone of every time shown, and the period in broker time and
 * in local time (B1-minimal-chart AC-23). */
export function RunHeader({ run, zone }: { run: Run; zone: string }) {
  const { record } = run;
  const { period } = record;
  return (
    <header className="flex flex-col gap-1 border-b px-4 py-3">
      <h1 translate="no" className="text-base font-semibold break-words">
        {record.strategy.type} {record.strategy.version} · {record.instrument.symbol}{" "}
        {record.timeframe}
      </h1>
      <p className="text-sm tabular-nums">
        {period.from} 00:00 server – {nextDay(period.to)} 00:00 server
      </p>
      <p className="text-sm tabular-nums">
        {formatLocal(isoSeconds(period.start_utc), zone)} –{" "}
        {formatLocal(isoSeconds(period.end_utc), zone)}
      </p>
      <p className="text-sm text-muted-foreground">Times in {zone}</p>
    </header>
  );
}
