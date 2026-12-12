import type { Trade, useTradesPage } from "@/api/queries";
import { Button } from "@/components/ui/button";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { orDash, signedPoints, signedR, signedUsd, signOf } from "@/lib/format";
import { type Key, useT } from "@/lib/i18n";
import { isoSeconds } from "@/lib/time";
import { cn } from "@/lib/utils";
import { ClickRow, clock, PagedPanel, PhoneRow, priceText } from "./Pager";

export type TableProps<T> = {
  page: ReturnType<typeof useTradesPage>;
  offset: number;
  onPage: (offset: number) => void;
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
  offset,
  onPage,
  zone,
  digits,
  narrow,
  onSelect,
  selected,
  onOpenTab,
}: TableProps<Trade> & { onOpenTab: (tab: "signals") => void }) {
  const t = useT();
  const trades = page.data?.trades ?? [];
  const when = (iso: string) => clock(isoSeconds(iso), zone);
  const reason = (x: Trade) => t(`exit_${x.exit_reason}` as Key);
  const dir = (x: Trade) => t(x.direction);
  return (
    <PagedPanel
      query={page}
      total={page.data?.total}
      what="what_trades"
      offset={offset}
      onPage={onPage}
      zone={zone}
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
          {trades.map((x) => (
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
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead className="text-right">{t("col_num")}</TableHead>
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
            </TableRow>
          </TableHeader>
          <TableBody className="tabular-nums">
            {trades.map((x) => (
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
              </ClickRow>
            ))}
          </TableBody>
        </Table>
      )}
    </PagedPanel>
  );
}
