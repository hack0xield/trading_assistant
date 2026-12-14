import { useState } from "react";
import { type LogLevel, type LogPage, useLogPage } from "@/api/queries";
import { ClickRow } from "@/components/ClickRow";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { DASH } from "@/lib/format";
import { type Key, useT } from "@/lib/i18n";
import { isoSeconds } from "@/lib/time";
import { cn } from "@/lib/utils";
import { clock, PagedPanel, PhoneRow } from "./Pager";

export type LogRow = LogPage["log"][number];

const LEVELS: LogLevel[] = ["info", "warning", "error"];
const LEVEL_KEY: Record<LogLevel, Key> = {
  info: "level_info",
  warning: "level_warning",
  error: "level_error",
};
const LEVEL_TONE: Record<LogLevel, string> = {
  info: "text-muted-foreground",
  warning: "text-warning",
  error: "text-error",
};
const GLYPH: Record<LogLevel, string> = { info: "", warning: "⚠ ", error: "✕ " };

export const logKey = (x: LogRow) =>
  `log:${x.time}:${x.source}:${x.trade}:${x.order_id}:${x.signal}:${x.message}`;

/** Rows each level shows: its own and every level above it (D-4, plan 1.7). */
export function levelCount(counts: LogPage["counts"], level: LogLevel): number {
  if (level === "error") return counts.error;
  if (level === "warning") return counts.warning + counts.error;
  return counts.info + counts.warning + counts.error;
}

/** The Log tab: a level control and 50 rows a page at that level or above (AC-24, AC-25,
 * AC-28, AC-32, AC-33, AC-37). AC-33's text is only for a log with no rows at any level. */
export function LogTab({
  runId,
  zone,
  narrow,
  selected,
  onSelect,
  sort = "asc",
  counts,
}: {
  runId: string;
  zone: string;
  narrow: boolean;
  selected?: string | null;
  onSelect: (row: LogRow) => void;
  /** A live or signal run's log opens newest first, with no flip button (B3-live-view AC-4). */
  sort?: "asc" | "desc";
  /** The update stream's counts: they replace the page's while a run is running (AC-3). */
  counts?: LogPage["counts"];
}) {
  const t = useT();
  const [level, setLevel] = useState<LogLevel>("info");
  const [offset, setOffset] = useState(0);
  const page = useLogPage(runId, level, offset, sort);
  const data = page.data;
  if (data?.recorded === false) return <p className="p-3 text-sm">{t("log_old")}</p>;
  const list = data?.log ?? [];
  const all = counts ?? data?.counts;
  const related = (x: LogRow) =>
    x.trade != null
      ? t("related_trade", { n: x.trade })
      : x.order_id != null
        ? t("related_order", { n: x.order_id })
        : x.signal != null
          ? t("related_signal", { n: x.signal })
          : DASH;
  const source = (x: LogRow) => t(`src_${x.source}` as Key);
  const levelText = (x: LogRow) => t(LEVEL_KEY[x.level]);
  return (
    <div>
      <fieldset
        aria-label={t("level_label")}
        className="m-3 inline-flex min-w-0 rounded-md border bg-background p-0.5"
      >
        {LEVELS.map((l) => (
          <button
            key={l}
            type="button"
            aria-pressed={level === l}
            onClick={() => {
              setLevel(l);
              setOffset(0);
            }}
            className={cn(
              "inline-flex min-h-8 items-center gap-1.5 rounded px-3 text-sm max-md:min-h-11 focus-visible:outline-2 focus-visible:outline-ring",
              level === l ? "bg-primary text-primary-foreground" : "text-foreground",
            )}
          >
            {t(LEVEL_KEY[l])}
            {all && <span className="tabular-nums opacity-80">{levelCount(all, l)}</span>}
          </button>
        ))}
      </fieldset>
      <PagedPanel
        query={page}
        total={data ? (counts ? levelCount(counts, level) : data.total) : undefined}
        what="what_log"
        offset={offset}
        onPage={setOffset}
        zone={zone}
        empty={all && levelCount(all, "info") > 0 ? t("log_level_empty") : t("log_empty")}
      >
        {narrow ? (
          <ul>
            {list.map((x) => (
              <PhoneRow
                key={logKey(x)}
                selected={selected === logKey(x)}
                onSelect={() => onSelect(x)}
                left1={
                  <span className={x.level === "info" ? undefined : LEVEL_TONE[x.level]}>
                    {GLYPH[x.level]}
                    <span className="text-foreground">{x.message}</span>
                  </span>
                }
                right1=""
                left2={clock(isoSeconds(x.time), zone)}
                right2={source(x)}
              />
            ))}
          </ul>
        ) : (
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>{t("col_time")}</TableHead>
                <TableHead>{t("col_level")}</TableHead>
                <TableHead>{t("col_source")}</TableHead>
                <TableHead>{t("col_message")}</TableHead>
                <TableHead>{t("col_related")}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody className="tabular-nums">
              {list.map((x) => (
                <ClickRow
                  key={logKey(x)}
                  selected={selected === logKey(x)}
                  onSelect={() => onSelect(x)}
                >
                  <TableCell>{clock(isoSeconds(x.time), zone)}</TableCell>
                  <TableCell className={LEVEL_TONE[x.level]}>{levelText(x)}</TableCell>
                  <TableCell>{source(x)}</TableCell>
                  <TableCell className="whitespace-normal">{x.message}</TableCell>
                  <TableCell>{related(x)}</TableCell>
                </ClickRow>
              ))}
            </TableBody>
          </Table>
        )}
      </PagedPanel>
    </div>
  );
}
