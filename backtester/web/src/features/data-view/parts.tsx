import type { ComponentProps, ReactNode } from "react";
import { Button } from "@/components/ui/button";
import { Table, TableCell, TableHead, TableRow } from "@/components/ui/table";
import { cn } from "@/lib/utils";

// The Data page's tables and titles by DESIGN.md (Components: Tables; Layout: Data), on top of the
// shared shadcn table, which other screens keep as it is.

/** A table with 13 px cells. */
export function DataTable({ className, ...props }: ComponentProps<typeof Table>) {
  return <Table className={cn("text-[13px]", className)} {...props} />;
}

/** A 28 px row, `surface-2` on hover. */
export function Tr({ className, ...props }: ComponentProps<typeof TableRow>) {
  return <TableRow className={cn("hover:bg-surface-2", className)} {...props} />;
}

/** A header cell: 12/500 muted. */
export function Th({ className, ...props }: ComponentProps<typeof TableHead>) {
  return (
    <TableHead
      className={cn("h-7 px-2.5 text-xs font-medium text-muted-foreground", className)}
      {...props}
    />
  );
}

/** A body cell of a 28 px row. */
export function Td({ className, ...props }: ComponentProps<typeof TableCell>) {
  return <TableCell className={cn("h-7 px-2.5 py-0", className)} {...props} />;
}

/** A row's button (Details, Versions) that fits a 28 px row. */
export function RowButton({ className, ...props }: ComponentProps<typeof Button>) {
  return (
    <Button
      variant="outline"
      size="sm"
      className={cn("h-6 px-2.5 text-xs", className)}
      {...props}
    />
  );
}

type TitleProps = {
  /** `h2` for a page section, `h3` inside one. */
  level?: 2 | 3;
  title: ReactNode;
  /** Muted text in the heading, after the title (a count, a range). */
  meta?: ReactNode;
  /** A note on the same line, after the heading. */
  note?: ReactNode;
};

/** A 13 px section title with its count and note inline (Data.png). */
export function Title({ level = 2, title, meta, note }: TitleProps) {
  const H = level === 2 ? "h2" : "h3";
  return (
    <div className="flex flex-wrap items-baseline gap-x-2.5 gap-y-0.5">
      <H className="text-[13px] font-semibold">
        {title}
        {meta !== undefined && meta !== "" && (
          <span className="ml-1.5 text-xs font-normal text-muted-foreground">{meta}</span>
        )}
      </H>
      {note !== undefined && <p className="text-xs text-muted-foreground">{note}</p>}
    </div>
  );
}
