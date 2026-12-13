import type { Order, Signal, useSignalsPage } from "@/api/queries";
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
import { useT } from "@/lib/i18n";
import { isoSeconds } from "@/lib/time";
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

export const signalKey = (x: Pick<Signal, "number">) => `signal:${x.number}`;

/** Signals, 50 a page (AC-23, AC-31, AC-37). */
export function SignalsTable({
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
}: {
  page: ReturnType<typeof useSignalsPage>;
  /** The table's row count, the same in both orders (B6-one-paint D-4). */
  total: number | undefined;
  offset: number;
  onPage: (offset: number) => void;
  order: Order;
  onFlip: () => void;
  zone: string;
  digits: number;
  narrow: boolean;
  onSelect: (row: Signal) => void;
  selected?: string | null;
}) {
  const t = useT();
  const list = page.data?.signals ?? [];
  // A flipped page still loading: the bars stay and placeholders hold the rows' place (AC-18).
  const waiting =
    page.data === undefined && total ? (
      <PlaceholderRows n={pageRows(offset, total)} narrow={narrow} columns={5} />
    ) : null;
  const when = (x: Signal) => clock(isoSeconds(x.time), zone);
  return (
    <PagedPanel
      query={page}
      total={total}
      what="what_signals"
      offset={offset}
      onPage={onPage}
      zone={zone}
      sort={narrow ? <SortButton order={order} onFlip={onFlip} /> : undefined}
      empty={t("no_signals")}
    >
      {narrow ? (
        <ul>
          {waiting}
          {list.map((x) => (
            <PhoneRow
              key={x.number}
              selected={selected === signalKey(x)}
              onSelect={() => onSelect(x)}
              left1={x.name}
              right1={priceText(x.price, digits)}
              left2={when(x)}
              right2={x.text ?? DASH}
            />
          ))}
        </ul>
      ) : (
        <Table>
          <TableHeader>
            <TableRow>
              <SortHeader label={t("col_num")} order={order} onFlip={onFlip} />
              <TableHead>{t("col_time")}</TableHead>
              <TableHead>{t("col_name")}</TableHead>
              <TableHead className="text-right">{t("col_price")}</TableHead>
              <TableHead>{t("col_text")}</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody className="tabular-nums">
            {waiting}
            {list.map((x) => (
              <ClickRow
                key={x.number}
                selected={selected === signalKey(x)}
                onSelect={() => onSelect(x)}
              >
                <TableCell className="text-right">{x.number}</TableCell>
                <TableCell>{when(x)}</TableCell>
                <TableCell>{x.name}</TableCell>
                <TableCell className="text-right">{priceText(x.price, digits)}</TableCell>
                <TableCell className="whitespace-normal">{x.text ?? DASH}</TableCell>
              </ClickRow>
            ))}
          </TableBody>
        </Table>
      )}
    </PagedPanel>
  );
}
