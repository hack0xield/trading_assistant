import type { UseQueryResult } from "@tanstack/react-query";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { useState } from "react";
import { Link, useParams } from "react-router";
import {
  ApiError,
  type RunRow,
  retry,
  type Strategies,
  useAccess,
  useRunList,
  useStrategies,
} from "@/api/queries";
import { Badge } from "@/components/ui/badge";
import { Button, buttonVariants } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { type Key, type Translate, useT } from "@/lib/i18n";
import { browserZone, formatLocal, isoSeconds } from "@/lib/time";
import { JobsBlock } from "./JobsBlock";
import { LiveNow, OpenRow, usd } from "./LiveNow";

export const PAGE_SIZE = 50;

type Type = Strategies["types"][number];

const link = (type: string, name?: string) =>
  `/strategies/${encodeURIComponent(type)}${name === undefined ? "" : `/${encodeURIComponent(name)}`}`;

/** `Could not load <what>: <status>` and Retry, in place of the data (AC-41). */
function ErrorStrip({ what, failed }: { what: Key; failed: UseQueryResult }) {
  const t = useT();
  const e = failed.error;
  const status = e instanceof ApiError && e.status !== null ? String(e.status) : t("no_answer");
  return (
    <div
      role="alert"
      className="flex flex-wrap items-center gap-3 rounded-md bg-error-bg px-3 py-2 text-sm text-error"
    >
      <span className="break-words">{t("load_error", { what: t(what), status })}</span>
      <Button variant="outline" size="sm" onClick={() => retry([failed])}>
        {t("retry")}
      </Button>
    </div>
  );
}

function TierBadge({ tier, runs }: { tier: string; runs: number }) {
  const t = useT();
  if (tier === "popular") return <Badge>{t("tier_popular", { n: runs })}</Badge>;
  if (tier === "rare") return <Badge variant="outline">{t("tier_rare", { n: runs })}</Badge>;
  return (
    <Badge variant="outline" className="text-muted-foreground">
      {tier === "untested" ? t("tier_untested") : tier}
    </Badge>
  );
}

const matches = (text: string, q: string) => text.toLowerCase().includes(q);

/** A type whose name matches keeps all its strategies; otherwise only the matching ones. */
function filterTypes(types: Type[], filter: string): Type[] {
  const q = filter.trim().toLowerCase();
  if (!q) return types;
  const out: Type[] = [];
  for (const type of types) {
    if (matches(type.type, q)) out.push(type);
    else {
      const strategies = type.strategies.filter((s) => matches(s.name, q));
      if (strategies.length > 0) out.push({ ...type, strategies });
    }
  }
  return out;
}

function StrategyList({ type, name }: { type?: string; name?: string }) {
  const t = useT();
  const strategies = useStrategies();
  const [filter, setFilter] = useState("");
  const types = strategies.data?.types ?? [];
  const count = types.reduce((n, x) => n + x.strategies.length, 0);
  return (
    <aside className="flex flex-col gap-3 border-b bg-surface p-4 md:w-72 md:shrink-0 md:border-r md:border-b-0">
      <div className="flex flex-wrap items-baseline gap-x-2">
        <h2 className="text-base font-semibold">{t("strategy_types")}</h2>
        {strategies.data && (
          <span className="text-xs text-muted-foreground">
            {t("types_and_strategies", { types: types.length, strategies: count })}
          </span>
        )}
      </div>
      <Input
        type="search"
        aria-label={t("filter_strategies")}
        placeholder={t("filter_strategies")}
        value={filter}
        onChange={(e) => setFilter(e.target.value)}
      />
      {strategies.isError && <ErrorStrip what="what_strategies" failed={strategies} />}
      {strategies.isPending && (
        <div
          role="status"
          aria-busy="true"
          aria-label={t("loading")}
          className="flex flex-col gap-2"
        >
          {[0, 1, 2, 3, 4].map((i) => (
            <Skeleton key={i} className="h-6 w-full" />
          ))}
        </div>
      )}
      <nav className="flex flex-col gap-4">
        {filterTypes(types, filter).map((x) => (
          <section key={x.type} className="flex flex-col gap-1">
            <Link
              to={link(x.type)}
              translate="no"
              aria-current={type === x.type && name === undefined ? "page" : undefined}
              className="flex items-baseline justify-between gap-2 rounded-sm py-1 text-sm font-semibold hover:bg-surface-2"
            >
              <span className="break-all">{x.type}</span>
              <span className="text-xs font-normal whitespace-nowrap text-muted-foreground">
                {t("version_runs", { version: x.version ?? "?", runs: x.runs })}
              </span>
            </Link>
            {x.strategies.map((s) => {
              const selected = type === x.type && name === s.name;
              return (
                <Link
                  key={s.name}
                  to={link(x.type, s.name)}
                  translate="no"
                  aria-current={selected ? "page" : undefined}
                  className={`flex items-center justify-between gap-2 rounded-sm px-2 py-1 text-sm hover:bg-surface-2 ${selected ? "bg-surface-2" : ""}`}
                >
                  <span className="break-all">{s.name}</span>
                  <TierBadge tier={s.tier} runs={s.runs} />
                </Link>
              );
            })}
          </section>
        ))}
      </nav>
    </aside>
  );
}

/** The whole row opens the run: a click or Enter in this tab, a Ctrl, Cmd or middle click in a new
 * one (AC-73–AC-75). The Run cell's link keeps its own behaviour. */
function RunTableRow({ run, zone }: { run: RunRow; zone: string }) {
  const t = useT();
  const url = `/runs/${run.run_id}`;
  return (
    <OpenRow runId={run.run_id}>
      <TableCell className="tabular-nums">
        {formatLocal(isoSeconds(run.created_utc), zone)}
      </TableCell>
      <TableCell>{t(`kind_${run.mode}` as Key)}</TableCell>
      <TableCell>{t(STATUS[run.status])}</TableCell>
      <TableCell translate="no">{run.strategy}</TableCell>
      <TableCell translate="no">
        {run.symbol} {run.timeframe}
      </TableCell>
      <TableCell className="tabular-nums">
        {run.first_day} – {run.last_day}
      </TableCell>
      <TableCell>{run.requester}</TableCell>
      <TableCell className="text-right tabular-nums">{run.trades}</TableCell>
      <TableCell
        className={`text-right tabular-nums ${run.net_usd > 0 ? "text-profit" : run.net_usd < 0 ? "text-loss" : ""}`}
      >
        {usd(run.net_usd)}
      </TableCell>
      <TableCell>
        <Link
          to={url}
          translate="no"
          onClick={(e) => e.stopPropagation()}
          onAuxClick={(e) => e.stopPropagation()}
          className="block max-w-32 truncate font-mono text-xs underline"
        >
          {run.run_id}
        </Link>
      </TableCell>
    </OpenRow>
  );
}

/** A run that is not running: its end state (AC-24); `done` is a backtest's. */
const STATUS: Record<RunRow["status"], Key> = {
  done: "status_completed",
  running: "status_live",
  stopped: "status_stopped",
  failed: "status_failed",
};

const COLUMNS: Key[] = [
  "col_created",
  "col_kind",
  "col_status",
  "col_strategy",
  "col_symbol_tf",
  "col_period",
  "col_requester",
  "col_trades",
  "col_net",
  "col_run",
];

function History({ type, name }: { type?: string; name?: string }) {
  const t = useT();
  const zone = browserZone();
  const [offset, setOffset] = useState(0);
  const list = useRunList(type, name, offset, PAGE_SIZE, false);
  const runs = list.data?.runs ?? [];
  const total = list.data?.total ?? 0;
  return (
    <section className="flex flex-col gap-2">
      <h2 className="flex flex-wrap items-baseline gap-2 text-base font-semibold">
        {t("history")}
        {list.data && <span className="text-xs font-normal text-muted-foreground">{total}</span>}
        <span className="text-xs font-normal text-muted-foreground">{t("times_in", { zone })}</span>
      </h2>
      {list.isError && <ErrorStrip what="what_runs" failed={list} />}
      {list.isPending && (
        <div
          role="status"
          aria-busy="true"
          aria-label={t("loading")}
          className="flex flex-col gap-2"
        >
          {[0, 1, 2, 3, 4].map((i) => (
            <Skeleton key={i} className="h-7 w-full" />
          ))}
        </div>
      )}
      {list.data && total === 0 && (
        <div className="rounded-md border bg-surface px-4 py-8 text-center">
          <p className="text-base font-semibold">{t("no_runs_title")}</p>
          <p className="text-sm text-muted-foreground">{t("no_runs_hint")}</p>
        </div>
      )}
      {list.data && total > 0 && (
        <div className="overflow-x-auto rounded-md border bg-surface">
          <Table>
            <TableHeader>
              <TableRow>
                {COLUMNS.map((c) => (
                  <TableHead
                    key={c}
                    className={c === "col_trades" || c === "col_net" ? "text-right" : ""}
                  >
                    {t(c)}
                  </TableHead>
                ))}
              </TableRow>
            </TableHeader>
            <TableBody>
              {runs.map((run) => (
                <RunTableRow key={run.run_id} run={run} zone={zone} />
              ))}
            </TableBody>
          </Table>
          <Pager t={t} offset={offset} shown={runs.length} total={total} onOffset={setOffset} />
        </div>
      )}
    </section>
  );
}

function Pager({
  t,
  offset,
  shown,
  total,
  onOffset,
}: {
  t: Translate;
  offset: number;
  shown: number;
  total: number;
  onOffset: (offset: number) => void;
}) {
  return (
    <div className="flex items-center justify-between gap-2 border-t px-3 py-2 text-xs text-muted-foreground">
      <span className="tabular-nums">
        {t("page_range", { from: offset + 1, to: offset + shown, total })}
      </span>
      <div className="flex gap-1">
        <Button
          variant="ghost"
          size="icon-sm"
          aria-label={t("previous_page")}
          disabled={offset === 0}
          onClick={() => onOffset(Math.max(0, offset - PAGE_SIZE))}
        >
          <ChevronLeft />
        </Button>
        <Button
          variant="ghost"
          size="icon-sm"
          aria-label={t("next_page")}
          disabled={offset + PAGE_SIZE >= total}
          onClick={() => onOffset(offset + PAGE_SIZE)}
        >
          <ChevronRight />
        </Button>
      </div>
    </div>
  );
}

/** Start live… opens Launch in Live on the entry of the page's type and strategy, a type alone on
 * its defaults, no type on the first type's defaults; only where writes are allowed (B3-live-
 * launcher AC-2, AC-43). */
function StartLive({ type, name }: { type?: string; name?: string }) {
  const t = useT();
  const access = useAccess();
  const strategies = useStrategies();
  if (access.data !== true) return null;
  const types = strategies.data?.types ?? [];
  const at = type ?? types[0]?.type;
  if (at === undefined) return null;
  const saved = types.find((x) => x.type === at)?.strategies.find((s) => s.name === name);
  const entry =
    name !== undefined && (strategies.data === undefined || (saved?.config ?? null) !== null)
      ? `config=${encodeURIComponent(at)}/${encodeURIComponent(name)}`
      : `type=${encodeURIComponent(at)}`;
  return (
    <Link to={`/launch?${entry}&mode=live`} className={buttonVariants({ variant: "outline" })}>
      {t("start_live_link")}
    </Link>
  );
}

/** `/strategies`, `/strategies/:type` and `/strategies/:type/:name` (AC-23, AC-24, AC-25). */
export function RunsPage() {
  const t = useT();
  const { type, name } = useParams();
  return (
    <div className="flex flex-1 flex-col md:flex-row">
      <StrategyList type={type} name={name} />
      <main className="flex min-w-0 flex-1 flex-col gap-4 p-4 md:p-6">
        <div className="flex flex-wrap items-center gap-3">
          <h1 translate="no" className="text-base font-semibold break-all">
            {type === undefined ? t("all_runs") : name === undefined ? type : `${type} / ${name}`}
          </h1>
          <StartLive type={type} name={name} />
        </div>
        <JobsBlock />
        <LiveNow key={`live/${type}/${name}`} type={type} name={name} />
        <History key={`${type}/${name}`} type={type} name={name} />
      </main>
    </div>
  );
}
