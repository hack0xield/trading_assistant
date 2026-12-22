import { type Breakdown, useBreakdown } from "@/api/queries";
import { Skeleton } from "@/components/ui/skeleton";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { orDash, pct, plain2, signedUsd, signOf } from "@/lib/format";
import { type Key, type Translate, useT } from "@/lib/i18n";
import { TabError } from "./Pager";

type Figures = Omit<Breakdown["by_hour"][number], "hour">;

const tone = (v: number) => {
  const s = signOf(v);
  return s > 0 ? "text-profit" : s < 0 ? "text-loss" : "";
};

const hourLabel = (h: number) => `${String(h).padStart(2, "0")}:00`;

function Group({
  title,
  head,
  rows,
  t,
}: {
  title: string;
  head: string;
  rows: { id: string; label: string; f: Figures }[];
  t: Translate;
}) {
  const num = "text-right tabular-nums";
  const th = "max-md:px-1 max-md:text-xs max-md:whitespace-normal";
  return (
    <section aria-label={title} className="flex flex-col gap-1">
      <h3 className="px-3 text-sm font-semibold">{title}</h3>
      <Table aria-label={title} className="md:table-fixed">
        <TableHeader>
          <TableRow>
            <TableHead className={`${th} max-md:pl-3`}>{head}</TableHead>
            <TableHead className={`${num} ${th}`}>{t("bd_col_trades")}</TableHead>
            <TableHead className={`${num} ${th}`}>{t("bd_col_win_rate")}</TableHead>
            <TableHead className={`${num} ${th}`}>{t("bd_col_net")}</TableHead>
            <TableHead className={`${num} ${th} max-md:pr-3`}>{t("bd_col_pf")}</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {rows.map(({ id, label, f }) => (
            <TableRow key={id} className="max-md:h-11">
              <TableCell className="max-md:pr-1 max-md:pl-3">{label}</TableCell>
              <TableCell className={`${num} max-md:px-1`}>{f.trades}</TableCell>
              <TableCell className={`${num} max-md:px-1`}>
                {orDash(f.win_rate, (v) => pct(v * 100))}
              </TableCell>
              <TableCell className={`${num} max-md:px-1 ${tone(f.net_usd)}`}>
                {signedUsd(f.net_usd)}
              </TableCell>
              <TableCell className={`${num} max-md:pr-3 max-md:pl-1`}>
                {orDash(f.profit_factor, plain2)}
              </TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </section>
  );
}

/** The Breakdown tab: the run's trades by session, direction, weekday and hour, as the API counts
 * them (B5-trade-breakdown AC-14–AC-20). */
export function BreakdownTab({ runId }: { runId: string }) {
  const t = useT();
  const query = useBreakdown(runId);
  const data = query.data;
  if (!data) {
    if (query.isError) return <TabError what="what_breakdown" query={query} />;
    return (
      <div aria-hidden="true" data-testid="tab-loading" className="flex flex-col gap-2 p-3">
        <Skeleton className="h-5 w-full" />
        <Skeleton className="h-5 w-2/3" />
      </div>
    );
  }
  const error = query.isError && <TabError what="what_breakdown" query={query} />;
  if (data.trades === 0 || data.time_zone === null)
    return (
      <div>
        {error}
        <div className="p-3 text-sm">{t("no_trades")}</div>
      </div>
    );
  const { zone, shift_hours: shift } = data.time_zone;
  const shiftText = shift === 0 ? "" : `, ${shift > 0 ? "+" : "−"}${Math.abs(shift)} h`;
  const label = (prefix: string, k: string) => t(`${prefix}${k}` as Key);
  // Saturday and Sunday only when they hold a trade (AC-17).
  const weekdays = data.by_weekday.filter(
    (d) => d.trades > 0 || (d.weekday !== "sat" && d.weekday !== "sun"),
  );
  return (
    <div className="flex flex-col gap-4 pb-3 text-sm">
      {error}
      <p className="px-3 pt-3 text-xs text-muted-foreground">
        {t("bd_zone", { zone, shift: shiftText })}
      </p>
      <Group
        title={t("bd_by_session")}
        head={t("bd_col_session")}
        t={t}
        rows={data.by_session.map((r) => ({
          id: r.session,
          label: label("bd_", r.session),
          f: r,
        }))}
      />
      <p className="-mt-3 px-3 text-xs text-muted-foreground">{t("bd_session_hours")}</p>
      <Group
        title={t("bd_by_direction")}
        head={t("bd_col_direction")}
        t={t}
        rows={data.by_direction.map((r) => ({ id: r.direction, label: t(r.direction), f: r }))}
      />
      <Group
        title={t("bd_by_weekday")}
        head={t("bd_col_weekday")}
        t={t}
        rows={weekdays.map((r) => ({ id: r.weekday, label: label("bd_", r.weekday), f: r }))}
      />
      <Group
        title={t("bd_by_hour")}
        head={t("bd_col_hour")}
        t={t}
        rows={data.by_hour.map((r) => ({ id: String(r.hour), label: hourLabel(r.hour), f: r }))}
      />
    </div>
  );
}
