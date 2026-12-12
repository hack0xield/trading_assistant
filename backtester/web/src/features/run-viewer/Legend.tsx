import type { ReactNode } from "react";
import type { Chart, Trade } from "@/api/queries";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { type Key, useT } from "@/lib/i18n";
import { cn } from "@/lib/utils";

type Element = Chart["elements"][number];

type Props = {
  /** The strategy type's name, the heading of the element group. */
  typeName: string;
  elements: Element[];
  trades: Trade[];
  /** Limit and stop orders placed; null while the orders load. */
  placed: number | null;
  hidden: ReadonlySet<string>;
  onToggle: (id: string, visible: boolean) => void;
  onShowAll: () => void;
  /** Gets the id of every row: trades, elements and panes (AC-76). */
  onHideAll: (ids: string[]) => void;
  /** Set in the phone sheet: shows the Done button. */
  onDone?: () => void;
  className?: string;
};

const color = (i: number) => `var(--element-${(i % 5) + 1})`;

function Sample({ children }: { children: ReactNode }) {
  return (
    <svg
      width="28"
      height="14"
      viewBox="0 0 28 14"
      aria-hidden="true"
      className="shrink-0 overflow-visible"
    >
      {children}
    </svg>
  );
}

const SAMPLES = {
  buy: (
    <Sample>
      <path d="M14 2 L19 11 H9 Z" fill="var(--buy)" />
    </Sample>
  ),
  short: (
    <Sample>
      <path d="M14 12 L19 3 H9 Z" fill="var(--short)" />
    </Sample>
  ),
  exit: (
    <Sample>
      <circle cx="14" cy="7" r="3.5" fill="var(--exit)" />
    </Sample>
  ),
  sltp: (
    <Sample>
      <path d="M2 4 H26" stroke="var(--profit)" strokeDasharray="4 3" />
      <path d="M2 10 H26" stroke="var(--loss)" strokeDasharray="4 3" />
    </Sample>
  ),
  orders: (
    <Sample>
      <path d="M2 7 H26" stroke="var(--muted-foreground)" strokeDasharray="4 3" />
    </Sample>
  ),
  equity: (
    <Sample>
      <path d="M2 11 H12 V3 H26" fill="none" stroke="var(--foreground)" strokeWidth="1.5" />
    </Sample>
  ),
  drawdown: (
    <Sample>
      <rect
        x="3"
        y="3"
        width="22"
        height="8"
        fill="var(--loss)"
        fillOpacity="0.18"
        stroke="var(--loss)"
      />
    </Sample>
  ),
};

function elementSample(kind: Element["kind"], i: number): ReactNode {
  const c = color(i);
  switch (kind) {
    case "line":
      return (
        <Sample>
          <path d="M2 11 L10 4 L18 9 L26 3" fill="none" stroke={c} strokeWidth="1.5" />
        </Sample>
      );
    case "level":
      return (
        <Sample>
          <path d="M2 10 H12 V4 H26" fill="none" stroke={c} />
        </Sample>
      );
    case "zone":
      return (
        <Sample>
          <rect x="3" y="3" width="22" height="8" fill={c} fillOpacity="0.12" stroke={c} />
        </Sample>
      );
    default:
      return (
        <Sample>
          <circle cx="14" cy="7" r="3" fill={c} />
        </Sample>
      );
  }
}

type RowData = { id: string; label: string; sample: ReactNode; count?: number; note?: string };

function Row({
  row,
  checked,
  onToggle,
}: {
  row: RowData;
  checked: boolean;
  onToggle: (id: string, visible: boolean) => void;
}) {
  return (
    // biome-ignore lint/a11y/noLabelWithoutControl: the Checkbox inside is the control
    <label
      className={cn(
        "flex h-7 cursor-pointer items-center gap-2 text-sm max-md:h-11",
        !checked && "text-muted-foreground",
      )}
    >
      <Checkbox
        checked={checked}
        aria-label={row.label}
        onCheckedChange={(next) => onToggle(row.id, next === true)}
      />
      {row.sample}
      <span translate="no" className="min-w-0 flex-1 truncate">
        {row.label}
      </span>
      {row.note && <span className="text-xs text-muted-foreground">{row.note}</span>}
      {row.count !== undefined && <span className="text-sm tabular-nums">{row.count}</span>}
    </label>
  );
}

/** The legend beside the chart: a checkbox, a sample and, where it applies, a count for each group
 * of trades, each declared element and each pane (AC-37). Checked means shown (AC-38, AC-55). */
export function Legend({
  typeName,
  elements,
  trades,
  placed,
  hidden,
  onToggle,
  onShowAll,
  onHideAll,
  onDone,
  className,
}: Props) {
  const t = useT();
  const named = (key: Key) => t(key);
  const longs = trades.filter((x) => x.direction === "long").length;
  const groups: { title: string; rows: RowData[] }[] = [
    {
      title: t("legend_trades"),
      rows: [
        { id: "buy", label: named("legend_buy"), sample: SAMPLES.buy, count: longs },
        {
          id: "short",
          label: named("legend_short"),
          sample: SAMPLES.short,
          count: trades.length - longs,
        },
        { id: "exit", label: named("legend_exit"), sample: SAMPLES.exit, count: trades.length },
        { id: "sltp", label: named("legend_sltp"), sample: SAMPLES.sltp },
        {
          id: "orders",
          label: named("legend_orders"),
          sample: SAMPLES.orders,
          count: placed ?? undefined,
        },
      ],
    },
    {
      title: typeName,
      rows: elements.map((e, i) => ({
        id: `element:${e.name}`,
        label: e.name,
        sample: elementSample(e.kind, i),
        note: e.has_final ? t("has_final") : undefined,
      })),
    },
    {
      title: t("legend_panes"),
      rows: [
        { id: "equity", label: named("legend_equity"), sample: SAMPLES.equity },
        { id: "drawdown", label: named("legend_drawdown"), sample: SAMPLES.drawdown },
      ],
    },
  ];
  const ids = groups.flatMap((g) => g.rows.map((row) => row.id));
  return (
    <section
      aria-label={t("legend")}
      className={cn("flex flex-col gap-2 rounded-md border bg-surface p-3", className)}
    >
      <div className="flex flex-wrap items-center justify-between gap-x-2 gap-y-1">
        <h2 className="text-sm font-semibold">{t("legend")}</h2>
        <div className="flex items-center gap-1">
          <Button
            variant="ghost"
            size="sm"
            className="max-md:h-11"
            disabled={hidden.size === 0}
            onClick={onShowAll}
          >
            {t("show_all")}
          </Button>
          <Button
            variant="ghost"
            size="sm"
            className="max-md:h-11"
            disabled={ids.every((id) => hidden.has(id))}
            onClick={() => onHideAll(ids)}
          >
            {t("hide_all")}
          </Button>
          {onDone && (
            <Button size="sm" className="max-md:h-11" onClick={onDone}>
              {t("done")}
            </Button>
          )}
        </div>
      </div>
      {groups.map((g) => (
        <div key={g.title} className="flex flex-col">
          <h3 translate="no" className="py-1 text-xs text-muted-foreground">
            {g.title}
          </h3>
          {g.rows.map((row) => (
            <Row key={row.id} row={row} checked={!hidden.has(row.id)} onToggle={onToggle} />
          ))}
        </div>
      ))}
      <div className="flex flex-col gap-1 border-t pt-2 text-xs text-muted-foreground">
        <span className="flex items-center gap-2">
          <Sample>
            <path d="M2 7 H26" stroke="var(--muted-foreground)" />
          </Sample>
          {t("legend_used")}
        </span>
        <span className="flex items-center gap-2">
          <Sample>
            <path d="M2 7 H26" stroke="var(--muted-foreground)" strokeDasharray="4 3" />
          </Sample>
          {t("legend_final")}
        </span>
      </div>
    </section>
  );
}
