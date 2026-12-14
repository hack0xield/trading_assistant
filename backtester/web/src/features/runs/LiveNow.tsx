import type { ReactNode } from "react";
import { Link, useNavigate } from "react-router";
import { type RunRow, useLiveRuns } from "@/api/queries";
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
import { browserZone, formatLocal, isoSeconds } from "@/lib/time";

/** A signed amount with a real minus: `+1,234.50`, `−188.40`, `0.00`. */
export function usd(n: number): string {
  const text = Math.abs(n).toLocaleString("en-US", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
  return `${n > 0 ? "+" : n < 0 ? "−" : ""}${text}`;
}

export const tone = (n: number) => (n > 0 ? "text-profit" : n < 0 ? "text-loss" : "");

/** A table row that opens a run: a click or Enter in this tab, a Ctrl, Cmd or middle click in a new
 * one (B2-run-panels AC-73–AC-75). A link inside it keeps its own behaviour. */
export function OpenRow({ runId, children }: { runId: string; children: ReactNode }) {
  const navigate = useNavigate();
  const url = `/runs/${runId}`;
  const openTab = () => window.open(url, "_blank", "noopener");
  return (
    <TableRow
      tabIndex={0}
      className="cursor-pointer hover:bg-surface-2 focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ring"
      onClick={(e) => (e.ctrlKey || e.metaKey ? openTab() : navigate(url))}
      onAuxClick={(e) => {
        if (e.button !== 1) return;
        e.preventDefault();
        openTab();
      }}
      onKeyDown={(e) => {
        if (e.key === "Enter" && e.target === e.currentTarget) navigate(url);
      }}
    >
      {children}
    </TableRow>
  );
}

function LiveRow({ run, zone }: { run: RunRow; zone: string }) {
  const t = useT();
  const url = `/runs/${run.run_id}`;
  const status = run.terminal_off_since
    ? t("status_terminal_off_short")
    : t(run.mode === "signal" ? "status_signal" : "status_live");
  return (
    <OpenRow runId={run.run_id}>
      <TableCell className={run.terminal_off_since ? "text-warning" : undefined}>
        <Link
          to={url}
          onClick={(e) => e.stopPropagation()}
          onAuxClick={(e) => e.stopPropagation()}
          className="underline"
        >
          {status}
        </Link>
      </TableCell>
      <TableCell>{t(run.mode === "signal" ? "kind_signal" : "kind_live")}</TableCell>
      <TableCell translate="no">{run.strategy}</TableCell>
      <TableCell translate="no">
        {run.symbol} {run.timeframe}
      </TableCell>
      <TableCell className="tabular-nums">
        {formatLocal(isoSeconds(run.created_utc), zone)}
      </TableCell>
      <TableCell>{run.requester}</TableCell>
      <TableCell className="text-right tabular-nums">
        {run.position ? t("trades_open", { closed: run.trades }) : run.trades}
      </TableCell>
      <TableCell className={`text-right tabular-nums ${tone(run.net_usd)}`}>
        {usd(run.net_usd)}
      </TableCell>
      <TableCell
        className={`text-right tabular-nums ${run.position ? tone(run.position.floating_usd) : ""}`}
      >
        {run.position ? usd(run.position.floating_usd) : DASH}
      </TableCell>
    </OpenRow>
  );
}

const RIGHT = new Set(["col_trades", "col_net", "col_open_pnl"]);
const COLUMNS = [
  "col_status",
  "col_kind",
  "col_strategy",
  "col_symbol_tf",
  "col_started",
  "col_requester",
  "col_trades",
  "col_net",
  "col_open_pnl",
] as const;

/** `Live now <n>` above History: the `running` runs of the selection, asked again every 3 s while
 * the tab is shown (AC-21, AC-22). Nothing shows while none runs or the list cannot be read
 * (AC-23); the next ask tries again. */
export function LiveNow({ type, name }: { type?: string; name?: string }) {
  const t = useT();
  const zone = browserZone();
  const live = useLiveRuns(type, name);
  const runs = live.data?.runs ?? [];
  if (runs.length === 0) return null;
  return (
    <section className="flex flex-col gap-2" aria-label={t("live_now")}>
      <h2 className="flex flex-wrap items-baseline gap-2 text-base font-semibold">
        {t("live_now")}
        <span className="text-xs font-normal text-muted-foreground tabular-nums">
          {runs.length}
        </span>
        <span className="text-xs font-normal text-muted-foreground">{t("times_in", { zone })}</span>
      </h2>
      <div className="overflow-x-auto rounded-md border bg-surface">
        <Table>
          <TableHeader>
            <TableRow>
              {COLUMNS.map((c) => (
                <TableHead key={c} className={RIGHT.has(c) ? "text-right" : ""}>
                  {t(c)}
                </TableHead>
              ))}
            </TableRow>
          </TableHeader>
          <TableBody>
            {runs.map((run) => (
              <LiveRow key={run.run_id} run={run} zone={zone} />
            ))}
          </TableBody>
        </Table>
      </div>
    </section>
  );
}
