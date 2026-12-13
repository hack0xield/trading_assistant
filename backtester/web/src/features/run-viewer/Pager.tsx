import type { UseQueryResult } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { ApiError, type Order, retry, TABLE_PAGE } from "@/api/queries";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { TableCell, TableHead, TableRow } from "@/components/ui/table";
import { DASH } from "@/lib/format";
import { type Key, useT } from "@/lib/i18n";
import { localParts } from "@/lib/time";

/** `YYYY-MM-DD HH:MM` in `zone` for UTC seconds; the zone is named once above the table (AC-29). */
export const clock = (seconds: number | null | undefined, zone: string) => {
  if (seconds == null) return DASH;
  const p = localParts(seconds, zone);
  return `${p.date} ${p.time}`;
};

/** A price in the instrument's digits (AC-29). */
export const priceText = (v: number | null | undefined, digits: number) =>
  v == null ? DASH : v.toFixed(digits);

/** The ▲/▼ side text of an order row; a value this code does not know shows as it came. */
export const sideKey = (side: string): Key | null =>
  side === "buy" ? "buy" : side === "sell" ? "sell" : null;

/** A table row that is also a button: Enter or Space selects it (AC-21–AC-23). */
export function ClickRow({
  onSelect,
  selected,
  children,
}: {
  onSelect: () => void;
  selected?: boolean;
  children: ReactNode;
}) {
  return (
    <TableRow
      tabIndex={0}
      aria-current={selected ? true : undefined}
      data-selected={selected ? "true" : undefined}
      className="cursor-pointer data-[selected=true]:bg-muted focus-visible:bg-muted focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ring"
      onClick={onSelect}
      onKeyDown={(e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          onSelect();
        }
      }}
    >
      {children}
    </TableRow>
  );
}

/** A two-line row below 768 px (AC-37): `first` and `second` each hold a left and a right part. */
export function PhoneRow({
  onSelect,
  selected,
  left1,
  right1,
  left2,
  right2,
}: {
  onSelect: () => void;
  selected?: boolean;
  left1: ReactNode;
  right1: ReactNode;
  left2: ReactNode;
  right2: ReactNode;
}) {
  return (
    <li className="border-b last:border-0">
      <button
        type="button"
        onClick={onSelect}
        aria-pressed={selected ? true : undefined}
        className="flex min-h-11 w-full flex-col gap-0.5 px-3 py-2 text-left text-sm aria-pressed:bg-muted focus-visible:bg-muted focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ring"
      >
        <span className="flex justify-between gap-3">
          <span className="min-w-0 break-words">{left1}</span>
          <span className="shrink-0 tabular-nums">{right1}</span>
        </span>
        <span className="flex justify-between gap-3 text-xs text-muted-foreground">
          <span className="min-w-0 break-words">{left2}</span>
          <span className="shrink-0 tabular-nums">{right2}</span>
        </span>
      </button>
    </li>
  );
}

/** How many rows the page at `offset` of `total` holds: `n` of `1–n of N` (B6-one-paint AC-18). */
export const pageRows = (offset: number, total: number) =>
  Math.max(0, Math.min(TABLE_PAGE, total - offset));

/** `n` placeholder rows of a table row's height while a flipped page loads, hidden from screen
 * readers (B6-one-paint AC-18, 7.5): desktop one text-sm line, phone the two lines of `PhoneRow`. */
export function PlaceholderRows({
  n,
  narrow,
  columns,
}: {
  n: number;
  narrow: boolean;
  columns: number;
}) {
  const keys = Array.from({ length: n }, (_, i) => i);
  if (narrow)
    return keys.map((i) => (
      <li
        key={i}
        aria-hidden="true"
        data-testid="row-placeholder"
        className="border-b last:border-0"
      >
        <div className="flex min-h-11 flex-col gap-0.5 px-3 py-2">
          <Skeleton className="h-5 w-full" />
          <Skeleton className="h-4 w-2/3" />
        </div>
      </li>
    ));
  return keys.map((i) => (
    <TableRow key={i} aria-hidden="true" data-testid="row-placeholder">
      <TableCell colSpan={columns}>
        <Skeleton className="h-5 w-full" />
      </TableCell>
    </TableRow>
  ));
}

/** The page of 50 that holds row `n` (from 1) of `total` in `order`: `⌊(n−1)/50⌋·50` oldest first,
 * `⌊(total−n)/50⌋·50` newest first (B6-table-navigation AC-14). */
export function pageOffset(n: number, total: number, order: Order): number {
  return Math.floor((order === "asc" ? n - 1 : total - n) / TABLE_PAGE) * TABLE_PAGE;
}

/** `11–20 of 42` with Previous and Next; the top and the footer bar both show it (AC-1, AC-2). */
function PageControls({
  offset,
  total,
  onPage,
}: {
  offset: number;
  total: number;
  onPage: (offset: number) => void;
}) {
  const t = useT();
  const to = Math.min(offset + TABLE_PAGE, total);
  return (
    <>
      <span className="tabular-nums">{t("pager_range", { from: offset + 1, to, total })}</span>
      <span className="flex gap-1">
        <Button
          variant="ghost"
          size="icon"
          className="max-md:size-11"
          aria-label={t("previous_page")}
          disabled={offset <= 0}
          onClick={() => onPage(Math.max(0, offset - TABLE_PAGE))}
        >
          ‹
        </Button>
        <Button
          variant="ghost"
          size="icon"
          className="max-md:size-11"
          aria-label={t("next_page")}
          disabled={to >= total}
          onClick={() => onPage(offset + TABLE_PAGE)}
        >
          ›
        </Button>
      </span>
    </>
  );
}

/** The bar under the rows. */
export function Pager(props: { offset: number; total: number; onPage: (offset: number) => void }) {
  return (
    <div
      data-testid="pager-bottom"
      className="flex items-center justify-between gap-3 border-t px-3 py-1 text-xs text-muted-foreground"
    >
      <PageControls {...props} />
    </div>
  );
}

const ARROW: Record<Order, string> = { asc: "↑", desc: "↓" };

/** A sortable column header: a button `<label> ↑|↓` with `aria-sort` on its cell (AC-8). */
export function SortHeader({
  label,
  order,
  onFlip,
}: {
  label: string;
  order: Order;
  onFlip: () => void;
}) {
  return (
    <TableHead className="text-right" aria-sort={order === "asc" ? "ascending" : "descending"}>
      <button
        type="button"
        onClick={onFlip}
        className="inline-flex items-center gap-1 rounded-sm hover:text-foreground focus-visible:outline-2 focus-visible:outline-ring"
      >
        {label} {ARROW[order]}
      </button>
    </TableHead>
  );
}

/** The narrow-screen sort button of the top bar: `↑ Oldest first` or `↓ Newest first` (AC-9). */
export function SortButton({ order, onFlip }: { order: Order; onFlip: () => void }) {
  const t = useT();
  return (
    <Button variant="outline" size="sm" className="max-md:h-11" onClick={onFlip}>
      {ARROW[order]} {t(order === "asc" ? "oldest_first" : "newest_first")}
    </Button>
  );
}

/** The tab's own error strip: reason, status and Retry; the rest of the viewer stays (AC-34). */
export function TabError({ what, query }: { what: Key; query: UseQueryResult }) {
  const t = useT();
  const err = query.error;
  const status =
    err instanceof ApiError && err.status !== null ? String(err.status) : t("no_answer");
  return (
    <div
      role="alert"
      className="m-3 flex flex-wrap items-center gap-3 rounded-md bg-error-bg px-3 py-2 text-sm text-error"
    >
      <span className="break-words">
        {t("load_error", { what: t(what), status })}
        {err instanceof ApiError && err.detail ? ` · ${err.detail}` : ""}
      </span>
      <Button variant="outline" size="sm" className="max-md:h-11" onClick={() => retry([query])}>
        {t("retry")}
      </Button>
    </div>
  );
}

/** What every paged tab shares: skeleton, error strip, empty text, caption, table and footer.
 * `total` is the table's, known in both orders: a flipped page still loading keeps both bars and
 * the table shows placeholder rows (B6-one-paint AC-18). */
export function PagedPanel({
  query,
  total,
  what,
  offset,
  onPage,
  zone,
  empty,
  sort,
  children,
}: {
  query: UseQueryResult;
  total: number | undefined;
  what: Key;
  offset: number;
  onPage: (offset: number) => void;
  zone: string;
  empty: ReactNode;
  /** The narrow-screen sort button, left of the range in the top bar (AC-9). */
  sort?: ReactNode;
  children: ReactNode;
}) {
  const t = useT();
  if (total === undefined || (query.data === undefined && query.isError)) {
    if (query.isError) return <TabError what={what} query={query} />;
    return (
      <div aria-hidden="true" data-testid="tab-loading" className="flex flex-col gap-2 p-3">
        <Skeleton className="h-5 w-full" />
        <Skeleton className="h-5 w-full" />
        <Skeleton className="h-5 w-2/3" />
      </div>
    );
  }
  if (total === 0) return <div className="p-3 text-sm">{empty}</div>;
  return (
    <div>
      {query.isError && <TabError what={what} query={query} />}
      <div
        data-testid="pager-top"
        className="flex flex-wrap items-center justify-between gap-x-3 px-3 py-1 text-xs text-muted-foreground"
      >
        <p className="py-1 max-md:w-full">{t("times_caption", { zone })}</p>
        <span className="flex items-center max-md:w-full max-md:justify-between">
          {sort ? <span className="md:hidden">{sort}</span> : null}
          <span className="flex items-center gap-3">
            <PageControls offset={offset} total={total} onPage={onPage} />
          </span>
        </span>
      </div>
      {children}
      <Pager offset={offset} total={total} onPage={onPage} />
    </div>
  );
}
