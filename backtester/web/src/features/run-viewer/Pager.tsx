import type { UseQueryResult } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { ApiError, retry, TABLE_PAGE } from "@/api/queries";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { TableRow } from "@/components/ui/table";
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

/** `11–20 of 42` with Previous and Next in the footer. */
export function Pager({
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
    <div className="flex items-center justify-between gap-3 border-t px-3 py-1 text-xs text-muted-foreground">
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
    </div>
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

/** What every paged tab shares: skeleton, error strip, empty text, caption, table and footer. */
export function PagedPanel({
  query,
  total,
  what,
  offset,
  onPage,
  zone,
  empty,
  children,
}: {
  query: UseQueryResult;
  total: number | undefined;
  what: Key;
  offset: number;
  onPage: (offset: number) => void;
  zone: string;
  empty: ReactNode;
  children: ReactNode;
}) {
  const t = useT();
  if (total === undefined) {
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
      <p className="px-3 py-2 text-xs text-muted-foreground">{t("times_caption", { zone })}</p>
      {children}
      <Pager offset={offset} total={total} onPage={onPage} />
    </div>
  );
}
