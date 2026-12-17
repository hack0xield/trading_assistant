import { useEffect, useRef } from "react";
import type { Order, Trade, useTradesPage } from "@/api/queries";
import { ClickRow } from "@/components/ClickRow";
import { Button } from "@/components/ui/button";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { DASH, orDash, signedPoints, signedR, signedUsd, signOf } from "@/lib/format";
import { type Key, useT } from "@/lib/i18n";
import { isoSeconds } from "@/lib/time";
import { cn } from "@/lib/utils";
import {
  clock,
  PagedPanel,
  PhoneRow,
  PlaceholderRows,
  pageRows,
  priceText,
  SortButton,
  SortHeader,
} from "./Pager";

export type TableProps<T> = {
  page: ReturnType<typeof useTradesPage>;
  /** The table's row count, the same in both orders (B6-one-paint D-4). */
  total: number | undefined;
  offset: number;
  onPage: (offset: number) => void;
  order: Order;
  onFlip: () => void;
  zone: string;
  digits: number;
  narrow: boolean;
  onSelect: (row: T) => void;
  /** Key of the highlighted row, if it is one of this table's. */
  selected?: string | null;
};

export const tradeKey = (x: Pick<Trade, "number">) => `trade:${x.number}`;

const tone = (v: number) => {
  const s = signOf(v);
  return s > 0 ? "text-profit" : s < 0 ? "text-loss" : "";
};

/** Trades, 50 a page (AC-21, AC-30, AC-37). Colour never stands alone: the sign is in the text. */
export function TradesTable({
  page,
  total,
  offset,
  onPage,
  order,
  onFlip,
  zone,
  digits,
  narrow,
  onSelect,
  selected,
  onOpenTab,
  scrollTo,
  onScrolled,
}: TableProps<Trade> & {
  onOpenTab: (tab: "signals") => void;
  /** A trade whose row to scroll just into view once its page shows (B6-table-navigation AC-18,
   * AC-19); `onScrolled` reports its `seq` when done. */
  scrollTo?: { seq: number; number: number } | null;
  onScrolled?: (seq: number) => void;
}) {
  const t = useT();
  const trades = page.data?.trades;
  // A flipped page still loading: the bars stay and placeholders hold the rows' place (AC-18).
  // Position and Tag show only where a trade of the page has a value (B1-independent-positions
  // AC-33); the tag is plain text, never markup (spec 9.1).
  const ids = (trades ?? []).some((x) => x.position_id != null || x.tag != null);
  const waiting =
    page.data === undefined && total ? (
      <PlaceholderRows n={pageRows(offset, total)} narrow={narrow} columns={11 + (ids ? 2 : 0)} />
    ) : null;
  const table = useRef<HTMLTableElement | null>(null);
  // Waits for the page holding the row: a load, or an error and Retry, come first (6.7).
  useEffect(() => {
    const at = trades?.findIndex((x) => x.number === scrollTo?.number) ?? -1;
    const row = at < 0 ? undefined : table.current?.tBodies[0]?.rows[at];
    if (!scrollTo || !row) return;
    row.scrollIntoView?.({ block: "nearest" });
    onScrolled?.(scrollTo.seq);
  }, [scrollTo, trades, onScrolled]);
  const when = (iso: string) => clock(isoSeconds(iso), zone);
  const reason = (x: Trade) => t(`exit_${x.exit_reason}` as Key);
  const dir = (x: Trade) => t(x.direction);
  return (
    <PagedPanel
      query={page}
      total={total}
      what="what_trades"
      offset={offset}
      onPage={onPage}
      zone={zone}
      sort={narrow ? <SortButton order={order} onFlip={onFlip} /> : undefined}
      empty={
        <span className="flex flex-wrap items-center gap-2">
          {t("no_trades")}
          <Button variant="link" className="px-0 max-md:h-11" onClick={() => onOpenTab("signals")}>
            {t("open_signals")}
          </Button>
        </span>
      }
    >
      {narrow ? (
        <ul>
          {waiting}
          {(trades ?? []).map((x) => (
            <PhoneRow
              key={x.number}
              selected={selected === tradeKey(x)}
              onSelect={() => onSelect(x)}
              left1={
                <>
                  #{x.number} {dir(x)} · {reason(x)}
                  {x.ambiguous && <> · {t("ambiguous")}</>}
                </>
              }
              right1={<span className={tone(x.usd)}>{signedUsd(x.usd)}</span>}
              left2={`${priceText(x.entry_price, digits)} → ${priceText(x.exit_price, digits)}`}
              right2={`${signedPoints(x.points)} ${t("pts_word")} · ${orDash(x.r, signedR)}`}
            />
          ))}
        </ul>
      ) : (
        <Table ref={table}>
          <TableHeader>
            <TableRow>
              <SortHeader label={t("col_num")} order={order} onFlip={onFlip} />
              <TableHead>{t("col_direction")}</TableHead>
              <TableHead>{t("col_entry_time")}</TableHead>
              <TableHead className="text-right">{t("col_entry")}</TableHead>
              <TableHead>{t("col_exit_time")}</TableHead>
              <TableHead className="text-right">{t("col_exit")}</TableHead>
              <TableHead className="text-right">{t("col_volume")}</TableHead>
              <TableHead className="text-right">{t("col_points")}</TableHead>
              <TableHead className="text-right">{t("col_pnl")}</TableHead>
              <TableHead className="text-right">{t("col_r")}</TableHead>
              <TableHead>{t("col_exit_reason")}</TableHead>
              {ids && <TableHead className="text-right">{t("col_position")}</TableHead>}
              {ids && <TableHead>{t("col_tag")}</TableHead>}
            </TableRow>
          </TableHeader>
          <TableBody className="tabular-nums">
            {waiting}
            {(trades ?? []).map((x) => (
              <ClickRow
                key={x.number}
                selected={selected === tradeKey(x)}
                onSelect={() => onSelect(x)}
              >
                <TableCell className="text-right">{x.number}</TableCell>
                <TableCell>{dir(x)}</TableCell>
                <TableCell>{when(x.entry_time)}</TableCell>
                <TableCell className="text-right">{priceText(x.entry_price, digits)}</TableCell>
                <TableCell>{when(x.exit_time)}</TableCell>
                <TableCell className="text-right">{priceText(x.exit_price, digits)}</TableCell>
                <TableCell className="text-right">{x.volume.toFixed(2)}</TableCell>
                <TableCell className={cn("text-right", tone(x.points))}>
                  {signedPoints(x.points)}
                </TableCell>
                <TableCell className={cn("text-right", tone(x.usd))}>{signedUsd(x.usd)}</TableCell>
                <TableCell className="text-right">{orDash(x.r, signedR)}</TableCell>
                <TableCell>
                  {reason(x)}
                  {x.ambiguous && <span className="text-warning"> {t("ambiguous")}</span>}
                </TableCell>
                {ids && <TableCell className="text-right">{x.position_id ?? DASH}</TableCell>}
                {ids && <TableCell>{x.tag ?? DASH}</TableCell>}
              </ClickRow>
            ))}
          </TableBody>
        </Table>
      )}
    </PagedPanel>
  );
}
