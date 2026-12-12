import { useState } from "react";
import { type PriceSymbol, useSymbolGaps, useSymbolMonths, useSymbolOutliers } from "@/api/queries";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { TableBody, TableHeader } from "@/components/ui/table";
import { gapLength, grouped } from "@/lib/format";
import { type Key, useT } from "@/lib/i18n";
import { isoSeconds, localParts } from "@/lib/time";
import { ErrorStrip } from "./DataPage";
import { MonthGrid } from "./MonthGrid";
import { DataTable, Td, Th, Title, Tr } from "./parts";

const PAGE = 10;

/** `YYYY-MM-DD HH:MM` of a stored UTC time in the browser's zone (AC-23). */
function stamp(iso: string, zone: string): string {
  const p = localParts(isoSeconds(iso), zone);
  return `${p.date} ${p.time}`;
}

const lastDayOf = (month: string): string => {
  const [y, m] = month.split("-").map(Number) as [number, number];
  return `${month}-${String(new Date(Date.UTC(y, m, 0)).getUTCDate()).padStart(2, "0")}`;
};

function Pager({
  what,
  offset,
  total,
  onChange,
}: {
  what: Key;
  offset: number;
  total: number;
  onChange: (offset: number) => void;
}) {
  const t = useT();
  if (total <= PAGE) return null;
  return (
    <div className="flex items-center gap-2 text-xs text-muted-foreground">
      <Button
        variant="outline"
        size="sm"
        disabled={offset === 0}
        aria-label={t("page_prev_of", { what: t(what) })}
        onClick={() => onChange(Math.max(0, offset - PAGE))}
      >
        ‹
      </Button>
      <span className="tabular-nums">
        {grouped(offset + 1)}–{grouped(Math.min(offset + PAGE, total))} / {grouped(total)}
      </span>
      <Button
        variant="outline"
        size="sm"
        disabled={offset + PAGE >= total}
        aria-label={t("page_next_of", { what: t(what) })}
        onClick={() => onChange(offset + PAGE)}
      >
        ›
      </Button>
    </div>
  );
}

function Heading({ title, meta }: { title: string; meta: string }) {
  return <Title level={3} title={title} meta={meta} />;
}

function Rows({ n }: { n: number }) {
  const t = useT();
  return (
    <div role="status" aria-busy="true" aria-label={t("loading")} className="flex flex-col gap-2">
      {Array.from({ length: n }, (_, i) => (
        // biome-ignore lint/suspicious/noArrayIndexKey: placeholder rows
        <Skeleton key={i} className="h-7 w-full" />
      ))}
    </div>
  );
}

function Gaps({ profile, symbol, zone }: { profile: string; symbol: string; zone: string }) {
  const t = useT();
  const [offset, setOffset] = useState(0);
  const q = useSymbolGaps(profile, symbol, PAGE, offset);
  return (
    <section className="flex flex-col gap-2">
      <Heading
        title={t("gaps_title")}
        meta={q.data ? t("gaps_meta", { total: grouped(q.data.total), n: q.data.gaps.length }) : ""}
      />
      {q.isError && <ErrorStrip what="what_gaps" failed={q} />}
      {q.isPending && <Rows n={3} />}
      {q.data && q.data.gaps.length === 0 && (
        <p className="text-[13px] text-muted-foreground">{t("no_gaps_found")}</p>
      )}
      {q.data && q.data.gaps.length > 0 && (
        <div className="overflow-x-auto rounded-md border bg-surface">
          <DataTable>
            <TableHeader>
              <Tr>
                <Th>{t("gap_col_start")}</Th>
                <Th>{t("gap_col_end")}</Th>
                <Th className="text-right">{t("gap_col_length")}</Th>
              </Tr>
            </TableHeader>
            <TableBody>
              {q.data.gaps.map((g) => (
                <Tr key={g.start}>
                  <Td className="tabular-nums">{stamp(g.start, zone)}</Td>
                  <Td className="tabular-nums">{stamp(g.end, zone)}</Td>
                  <Td className="text-right tabular-nums">{gapLength(g.minutes)}</Td>
                </Tr>
              ))}
            </TableBody>
          </DataTable>
        </div>
      )}
      {q.data && (
        <Pager what="what_gaps" offset={offset} total={q.data.total} onChange={setOffset} />
      )}
    </section>
  );
}

function Outliers({ profile, symbol, zone }: { profile: string; symbol: string; zone: string }) {
  const t = useT();
  const [offset, setOffset] = useState(0);
  const q = useSymbolOutliers(profile, symbol, PAGE, offset);
  return (
    <section className="flex flex-col gap-2">
      <Heading title={t("outliers_title")} meta={t("outliers_meta")} />
      {q.isError && <ErrorStrip what="what_outliers" failed={q} />}
      {q.isPending && <Rows n={2} />}
      {q.data && q.data.outliers.length === 0 && (
        <p className="text-[13px] text-muted-foreground">{t("no_outliers_found")}</p>
      )}
      {q.data && q.data.outliers.length > 0 && (
        <div className="overflow-x-auto rounded-md border bg-surface">
          <DataTable>
            <TableHeader>
              <Tr>
                <Th>{t("outlier_col_bar")}</Th>
                <Th>{t("outlier_col_reason")}</Th>
              </Tr>
            </TableHeader>
            <TableBody>
              {q.data.outliers.map((o) => (
                <Tr key={o.time}>
                  <Td className="tabular-nums">{stamp(o.time, zone)}</Td>
                  <Td>{t(o.reason === "range" ? "outlier_range" : "outlier_invalid")}</Td>
                </Tr>
              ))}
            </TableBody>
          </DataTable>
        </div>
      )}
      {q.data && (
        <Pager what="what_outliers" offset={offset} total={q.data.total} onChange={setOffset} />
      )}
    </section>
  );
}

type Props = { profile: string; row: PriceSymbol; zone: string };

/** The selected symbol's months, gaps, outlier bars and closed weekdays (AC-19, AC-20). */
export function SymbolPanel({ profile, row, zone }: Props) {
  const t = useT();
  const symbol = row.symbol;
  const months = useSymbolMonths(profile, symbol);
  const current = months.data?.months.find((m) => m.status === "current")?.month;
  const closed = months.data?.closed_weekdays ?? null;
  const checked = row.gaps !== null;

  const firstDay =
    row.cached_from &&
    (row.history_from?.slice(0, 7) === row.cached_from
      ? row.history_from
      : `${row.cached_from}-01`);
  const sub =
    row.cached_from && row.cached_to && firstDay
      ? t("sym_sub", {
          n: grouped(row.months),
          from: firstDay,
          to: lastDayOf(row.cached_to),
          current: current ?? "",
        })
      : t("sym_sub_none");

  return (
    <section
      aria-label={t("sym_title", { symbol })}
      className="flex flex-col gap-4 rounded-md border bg-surface p-4"
    >
      <Title title={<span translate="no">{t("sym_title", { symbol })}</span>} meta={sub} />
      <div className="grid grid-cols-[minmax(0,1fr)] gap-8 lg:grid-cols-2">
        <div className="min-w-0">
          {months.isError && <ErrorStrip what="what_months" failed={months} />}
          {months.isPending && <Rows n={6} />}
          {months.data && <MonthGrid symbol={symbol} months={months.data.months} />}
        </div>
        {checked && (
          <div className="flex min-w-0 flex-col gap-5">
            <Gaps profile={profile} symbol={symbol} zone={zone} />
            <Outliers profile={profile} symbol={symbol} zone={zone} />
            {closed && closed.length > 0 && (
              <section className="flex flex-col gap-1">
                <h3 className="text-[13px] font-semibold">{t("closed_title")}</h3>
                <p className="text-[13px] text-muted-foreground">
                  {t("closed_line", {
                    n: grouped(row.closed_weekdays ?? closed.length),
                    from: (closed[0] as string).slice(0, 7),
                    to: (closed[closed.length - 1] as string).slice(0, 7),
                    dates:
                      closed.length > 1
                        ? t("closed_and", {
                            a: closed[closed.length - 2] as string,
                            b: closed[closed.length - 1] as string,
                          })
                        : (closed[0] as string),
                  })}
                </p>
              </section>
            )}
          </div>
        )}
      </div>
    </section>
  );
}
