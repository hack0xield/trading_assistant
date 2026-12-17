import type { Order, useOrdersPage } from "@/api/queries";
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
import {
  clock,
  PagedPanel,
  PhoneRow,
  PlaceholderRows,
  pageRows,
  priceText,
  SortButton,
  SortHeader,
  sideKey,
} from "./Pager";

/** One order event of the page, read from the columns by index. */
export type OrderRow = {
  orderId: number | null;
  time: number;
  event: string;
  type: string;
  side: string;
  volume: number | null;
  price: number | null;
  sl: number | null;
  tp: number | null;
  expires: number | null;
  fillPrice: number | null;
  reason: string | null;
  positionId: number | null;
  tag: string | null;
};

function rows(page: ReturnType<typeof useOrdersPage>["data"]): OrderRow[] {
  const o = page?.orders;
  if (!o) return [];
  return o.time.map((time, i) => ({
    orderId: o.order_id[i] ?? null,
    time,
    event: o.event[i] ?? "",
    type: o.type[i] ?? "",
    side: o.side[i] ?? "",
    volume: o.volume[i] ?? null,
    price: o.price[i] ?? null,
    sl: o.sl[i] ?? null,
    tp: o.tp[i] ?? null,
    expires: o.expires[i] ?? null,
    fillPrice: o.fill_price[i] ?? null,
    reason: o.reason[i] ?? null,
    positionId: o.position_id?.[i] ?? null,
    tag: o.tag?.[i] ?? null,
  }));
}

export const orderKey = (x: OrderRow) => `order:${x.time}:${x.orderId}:${x.event}`;

/** Order events, 50 a page (AC-22, AC-31, AC-37). */
export function OrdersTable({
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
  page: ReturnType<typeof useOrdersPage>;
  /** The table's row count, the same in both orders (B6-one-paint D-4). */
  total: number | undefined;
  offset: number;
  onPage: (offset: number) => void;
  order: Order;
  onFlip: () => void;
  zone: string;
  digits: number;
  narrow: boolean;
  onSelect: (row: OrderRow) => void;
  selected?: string | null;
}) {
  const t = useT();
  const list = rows(page.data);
  // A flipped page still loading: the bars stay and placeholders hold the rows' place (AC-18).
  // Position and Tag show only where a row of the page has a value (B1-independent-positions AC-33).
  const ids = list.some((x) => x.positionId != null || x.tag != null);
  const waiting =
    page.data === undefined && total ? (
      <PlaceholderRows n={pageRows(offset, total)} narrow={narrow} columns={12 + (ids ? 2 : 0)} />
    ) : null;
  const side = (x: OrderRow) => {
    const k = sideKey(x.side);
    return k ? t(k) : x.side;
  };
  const id = (x: OrderRow) => x.orderId ?? DASH;
  return (
    <PagedPanel
      query={page}
      total={total}
      what="what_orders"
      offset={offset}
      onPage={onPage}
      zone={zone}
      sort={narrow ? <SortButton order={order} onFlip={onFlip} /> : undefined}
      empty={t("no_orders")}
    >
      {narrow ? (
        <ul>
          {waiting}
          {list.map((x, i) => (
            <PhoneRow
              // biome-ignore lint/suspicious/noArrayIndexKey: rows have no unique ID, the page is fixed
              key={i}
              onSelect={() => onSelect(x)}
              selected={selected === orderKey(x)}
              left1={`#${id(x)} ${side(x)} ${x.type} · ${x.event}`}
              right1={priceText(x.price, digits)}
              left2={clock(x.time, zone)}
              right2={x.volume == null ? DASH : x.volume.toFixed(2)}
            />
          ))}
        </ul>
      ) : (
        <Table>
          <TableHeader>
            <TableRow>
              <SortHeader label={t("col_order_id")} order={order} onFlip={onFlip} />
              <TableHead>{t("col_time")}</TableHead>
              <TableHead>{t("col_event")}</TableHead>
              <TableHead>{t("col_type")}</TableHead>
              <TableHead>{t("col_side")}</TableHead>
              <TableHead className="text-right">{t("col_volume")}</TableHead>
              <TableHead className="text-right">{t("col_price")}</TableHead>
              <TableHead className="text-right">{t("col_sl")}</TableHead>
              <TableHead className="text-right">{t("col_tp")}</TableHead>
              <TableHead>{t("col_expires")}</TableHead>
              <TableHead className="text-right">{t("col_fill")}</TableHead>
              <TableHead>{t("col_reason")}</TableHead>
              {ids && <TableHead className="text-right">{t("col_position")}</TableHead>}
              {ids && <TableHead>{t("col_tag")}</TableHead>}
            </TableRow>
          </TableHeader>
          <TableBody className="tabular-nums">
            {waiting}
            {list.map((x, i) => (
              // biome-ignore lint/suspicious/noArrayIndexKey: rows have no unique ID, the page is fixed
              <ClickRow key={i} selected={selected === orderKey(x)} onSelect={() => onSelect(x)}>
                <TableCell className="text-right">{id(x)}</TableCell>
                <TableCell>{clock(x.time, zone)}</TableCell>
                <TableCell>{x.event}</TableCell>
                <TableCell>{x.type}</TableCell>
                <TableCell>{side(x)}</TableCell>
                <TableCell className="text-right">
                  {x.volume == null ? DASH : x.volume.toFixed(2)}
                </TableCell>
                <TableCell className="text-right">{priceText(x.price, digits)}</TableCell>
                <TableCell className="text-right">{priceText(x.sl, digits)}</TableCell>
                <TableCell className="text-right">{priceText(x.tp, digits)}</TableCell>
                <TableCell>{clock(x.expires, zone)}</TableCell>
                <TableCell className="text-right">{priceText(x.fillPrice, digits)}</TableCell>
                <TableCell>{x.reason ?? DASH}</TableCell>
                {ids && <TableCell className="text-right">{x.positionId ?? DASH}</TableCell>}
                {ids && <TableCell>{x.tag ?? DASH}</TableCell>}
              </ClickRow>
            ))}
          </TableBody>
        </Table>
      )}
    </PagedPanel>
  );
}
