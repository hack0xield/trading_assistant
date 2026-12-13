import type { ReactNode } from "react";
import { TableRow } from "@/components/ui/table";
import { cn } from "@/lib/utils";

/** A table row that is also a button: click, Enter or Space selects it; `className` sets the page's look. */
export function ClickRow({
  onSelect,
  selected,
  className,
  children,
}: {
  onSelect: () => void;
  selected?: boolean;
  className?: string;
  children: ReactNode;
}) {
  return (
    <TableRow
      tabIndex={0}
      aria-current={selected ? true : undefined}
      data-selected={selected ? "true" : undefined}
      className={cn(
        "cursor-pointer data-[selected=true]:bg-muted focus-visible:bg-muted focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ring",
        className,
      )}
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
