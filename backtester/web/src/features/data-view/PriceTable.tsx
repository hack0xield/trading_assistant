import type { PriceSymbol, Prices } from "@/api/queries";
import { Skeleton } from "@/components/ui/skeleton";
import { TableBody, TableHeader } from "@/components/ui/table";
import { DASH, gapLength, grouped, orDash } from "@/lib/format";
import { type Key, useT } from "@/lib/i18n";
import { DataTable, RowButton, Td, Th, Tr } from "./parts";

const COLUMNS: { key: Key; right: boolean }[] = [
  { key: "price_col_symbol", right: false },
  { key: "price_col_from", right: false },
  { key: "price_col_to", right: false },
  { key: "price_col_months", right: true },
  { key: "price_col_history", right: false },
  { key: "price_col_gaps", right: true },
  { key: "price_col_longest", right: true },
  { key: "price_col_closed", right: true },
  { key: "price_col_outliers", right: true },
  { key: "price_col_calendar", right: false },
];

type RowProps = {
  row: PriceSymbol;
  calendar: Prices["calendar"];
  selected: boolean;
  onDetails: (symbol: string) => void;
};

function PriceRow({ row, calendar, selected, onDetails }: RowProps) {
  const t = useT();
  const cached = row.months > 0;
  return (
    <Tr data-selected={selected || undefined} className="data-[selected]:bg-surface-2">
      <Td translate="no" className="font-medium">
        {row.symbol}
      </Td>
      <Td className="tabular-nums">{cached ? orDash(row.cached_from, String) : t("not_cached")}</Td>
      <Td className="tabular-nums">{orDash(row.cached_to, String)}</Td>
      <Td className="text-right tabular-nums">{grouped(row.months)}</Td>
      <Td className="tabular-nums">{orDash(row.history_from, String)}</Td>
      <Td className="text-right tabular-nums">
        {orDash(row.gaps, (n) => (n === 0 ? grouped(n) : `⚠ ${grouped(n)}`))}
      </Td>
      <Td className="text-right tabular-nums">
        {orDash(row.longest_gap, (g) => gapLength(g.minutes))}
      </Td>
      <Td className="text-right tabular-nums">{orDash(row.closed_weekdays, grouped)}</Td>
      <Td className="text-right tabular-nums">{orDash(row.outliers, grouped)}</Td>
      <Td translate="no" className="tabular-nums">
        {calendar ? `v${calendar.version}` : DASH}
      </Td>
      <Td className="text-right">
        <RowButton
          aria-label={t("price_details_for", { symbol: row.symbol })}
          aria-pressed={selected}
          onClick={() => onDetails(row.symbol)}
        >
          {t("price_details")}
        </RowButton>
      </Td>
    </Tr>
  );
}

type Props = {
  symbols: PriceSymbol[];
  calendar: Prices["calendar"];
  selected: string | null;
  /** The Details button of a row (the symbol panel opens from it). */
  onDetails: (symbol: string) => void;
};

/** One row per symbol of the profile (AC-16, AC-18). */
export function PriceTable({ symbols, calendar, selected, onDetails }: Props) {
  const t = useT();
  return (
    <div className="overflow-x-auto rounded-md border bg-surface">
      <DataTable>
        <TableHeader>
          <Tr>
            {COLUMNS.map((c) => (
              <Th key={c.key} className={c.right ? "text-right" : ""}>
                {t(c.key)}
              </Th>
            ))}
            <Th />
          </Tr>
        </TableHeader>
        <TableBody>
          {symbols.map((row) => (
            <PriceRow
              key={row.symbol}
              row={row}
              calendar={calendar}
              selected={selected === row.symbol}
              onDetails={onDetails}
            />
          ))}
        </TableBody>
      </DataTable>
    </div>
  );
}

/** Skeleton rows in the shape of the table (AC-28). */
export function PriceTableSkeleton() {
  const t = useT();
  return (
    <div role="status" aria-busy="true" aria-label={t("loading")} className="flex flex-col gap-2">
      {[0, 1, 2, 3].map((i) => (
        <Skeleton key={i} className="h-7 w-full" />
      ))}
    </div>
  );
}
