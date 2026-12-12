import type { useSymbolMonths } from "@/api/queries";
import { type Key, useT } from "@/lib/i18n";

export type SymbolMonth = NonNullable<ReturnType<typeof useSymbolMonths>["data"]>["months"][number];

const LEGEND: { status: SymbolMonth["status"]; gaps: boolean; label: Key }[] = [
  { status: "cached", gaps: false, label: "month_cached" },
  { status: "cached", gaps: true, label: "month_gaps" },
  { status: "not_cached", gaps: false, label: "month_not_cached" },
  { status: "current", gaps: false, label: "month_current" },
  { status: "before_history", gaps: false, label: "month_before" },
];

const CELL = "inline-flex h-5 w-7 items-center justify-center rounded-[3px] text-xs tabular-nums";
/** The legend's smaller samples (`design/screens/Data.png`). */
const SAMPLE =
  "inline-flex h-3 w-4 items-center justify-center rounded-[2px] text-[9px] leading-none tabular-nums";

function cellClass(status: SymbolMonth["status"], gaps: boolean, base = CELL): string {
  if (status === "cached") {
    return gaps
      ? `${base} border border-warning bg-warning-bg font-medium text-warning`
      : `${base} border bg-surface-2`;
  }
  if (status === "not_cached") return `${base} border border-dashed`;
  if (status === "current") return `${base} border border-dashed border-foreground`;
  return base;
}

const hasGaps = (m: SymbolMonth) => m.status === "cached" && (m.gaps ?? 0) > 0;

/** One row per year, one 28×20 cell per month (AC-20). Never colour alone: gaps show their count. */
export function MonthGrid({ symbol, months }: { symbol: string; months: SymbolMonth[] }) {
  const t = useT();
  const names = t("month_names").split(",");
  const byMonth = new Map(months.map((m) => [m.month, m]));
  const first = months[0]?.month.slice(0, 4);
  const last = months[months.length - 1]?.month.slice(0, 4);
  const years: string[] = [];
  if (first && last) for (let y = Number(first); y <= Number(last); y++) years.push(String(y));

  const label = (m: SymbolMonth): string => {
    const state = t(
      m.status === "cached"
        ? hasGaps(m)
          ? "month_gaps"
          : "month_cached"
        : m.status === "not_cached"
          ? "month_not_cached"
          : m.status === "current"
            ? "month_current"
            : "month_before",
    );
    const parts = [m.month, state];
    if (hasGaps(m)) parts.push(t("month_gaps_n", { n: m.gaps ?? 0 }));
    if (m.version !== null) parts.push(`v${m.version}`);
    return parts.join(", ");
  };

  return (
    <div className="flex flex-col gap-2">
      <div className="overflow-x-auto">
        <table
          aria-label={t("month_grid", { symbol })}
          className="border-separate border-spacing-1"
        >
          <thead>
            <tr>
              <td />
              {names.map((n) => (
                <th
                  key={n}
                  scope="col"
                  className="w-7 text-center text-xs font-normal text-muted-foreground"
                >
                  {n}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {years.map((y) => (
              <tr key={y}>
                <th
                  scope="row"
                  className="pr-2 text-right text-xs font-normal tabular-nums text-muted-foreground"
                >
                  {y}
                </th>
                {names.map((n, i) => {
                  const m = byMonth.get(`${y}-${String(i + 1).padStart(2, "0")}`);
                  return (
                    <td key={n} className="p-0 text-center">
                      {m && (
                        <span
                          role="img"
                          aria-label={label(m)}
                          title={label(m)}
                          className={cellClass(m.status, hasGaps(m))}
                        >
                          {hasGaps(m) ? m.gaps : m.status === "current" ? "·" : ""}
                        </span>
                      )}
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <ul className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground">
        {LEGEND.map((l) => (
          <li key={l.label} className="flex items-center gap-1.5">
            <span aria-hidden="true" className={cellClass(l.status, l.gaps, SAMPLE)}>
              {l.gaps ? "2" : l.status === "current" ? "·" : ""}
            </span>
            {t(l.label)}
          </li>
        ))}
      </ul>
    </div>
  );
}
