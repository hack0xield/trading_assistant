import type { UseQueryResult } from "@tanstack/react-query";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useParams } from "react-router";
import {
  ApiError,
  type Chart,
  type Run,
  retry,
  type Signal,
  type Trade,
  useChartRange,
  useEquity,
  useOrders,
  useRun,
  useStrategies,
  useTrades,
} from "@/api/queries";
import { type Equity, type Orders, placedCount } from "@/chart/orders";
import { type PriceState, RunChart, type RunChartHandle } from "@/chart/RunChart";
import {
  highestSeconds,
  needsLoad,
  type Range,
  requestRange,
  rowTarget,
  runSpan,
  type Step,
  type Target,
  tradeTarget,
  unmoved,
} from "@/chart/range";
import { Button, buttonVariants } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { type Key, useT } from "@/lib/i18n";
import { isRunId } from "@/lib/runId";
import { browserZone, isoSeconds } from "@/lib/time";
import { ChartHeader } from "./ChartHeader";
import { KeyStats, StatsGrid } from "./KeyStats";
import { Legend } from "./Legend";
import { type LogRow, logKey } from "./LogTab";
import { type OrderRow, orderKey } from "./OrdersTable";
import { RefusedStrip } from "./RefusedStrip";
import { ReusedNote } from "./ReusedNote";
import { RunHeader } from "./RunHeader";
import { type Reveal, RunTabs, type TabId, useNarrow } from "./RunTabs";
import { signalKey } from "./SignalsTable";
import { tradeKey } from "./TradesTable";
import { WarningStrip } from "./WarningStrip";

const DEBOUNCE_MS = 200;

function Message({ children }: { children: React.ReactNode }) {
  return (
    <p aria-live="polite" className="px-1 py-3 text-sm break-words">
      {children}
    </p>
  );
}

/** `Could not load <what>: <status>` and Retry, which repeats only the failed requests
 * (AC-41). The page keeps its layout around it. */
function ErrorStrip({ failed }: { failed: { what: Key; query: UseQueryResult }[] }) {
  const t = useT();
  const first = failed[0]?.query.error;
  const status =
    first instanceof ApiError && first.status !== null ? String(first.status) : t("no_answer");
  return (
    <div
      role="alert"
      className="flex flex-wrap items-center gap-3 rounded-md bg-error-bg px-3 py-2 text-sm text-error"
    >
      <span className="break-words">
        {t("load_error", { what: failed.map((f) => t(f.what)).join(", "), status })}
      </span>
      <Button
        variant="outline"
        size="sm"
        className="max-md:h-11"
        onClick={() => retry(failed.map((f) => f.query))}
      >
        {t("retry")}
      </Button>
    </div>
  );
}

/** Skeletons in the shape of the layout, no spinner (AC-40). */
function ChartSkeleton() {
  const t = useT();
  return (
    <div
      role="status"
      aria-busy="true"
      aria-label={t("loading")}
      className="flex min-h-96 flex-1 flex-col gap-2 rounded-md border bg-surface p-3"
    >
      <Skeleton className="h-6 w-1/3" />
      <Skeleton className="w-full flex-1" />
    </div>
  );
}

function HeaderSkeleton() {
  return (
    <div className="flex flex-col gap-2" aria-hidden="true">
      <Skeleton className="h-4 w-48" />
      <Skeleton className="h-6 w-80 max-w-full" />
      <Skeleton className="h-4 w-full max-w-xl" />
    </div>
  );
}

/** No run for this link: the ID, why, and the way on (AC-42, AC-43). */
function NotFound({ runId, reason }: { runId: string; reason: Key }) {
  const t = useT();
  return (
    <main className="flex flex-1 flex-col gap-3 bg-background p-5">
      <h1 className="text-xl font-semibold">{t("not_found_title")}</h1>
      <p className="text-xs text-muted-foreground">
        {t("not_found_link_to")}{" "}
        <code className="font-mono break-all text-foreground">{runId}</code>
      </p>
      <div className="flex max-w-2xl flex-col items-start gap-3 rounded-md border bg-surface p-4">
        <p className="text-sm">{t(reason)}</p>
        <Link to="/strategies" className={buttonVariants({ variant: "outline" })}>
          {t("open_runs")}
        </Link>
      </div>
    </main>
  );
}

/** What a clicked row asks of the chart: a jump to a trade, as › makes, or to a time (AC-1,
 * AC-2). `seq` makes a second click on the same row ask again (AC-26, AC-27). */
type Jump = { seq: number; trade: number } | { seq: number; time: number };

const FOCUSABLE = 'button:not([disabled]), [role="checkbox"], a[href]';

/** The run at `/runs/:runId` (B2-run-viewer AC-26–AC-31, AC-40–AC-44, AC-58). */
export function RunViewer() {
  const runId = useParams().runId ?? "";
  const valid = isRunId(runId);
  const run = useRun(runId, valid);
  if (!valid) return <NotFound runId={runId} reason="not_a_run_id" />;
  if (run.error instanceof ApiError && run.error.status === 404) {
    return <NotFound runId={runId} reason="no_such_run" />;
  }
  return <Loaded runId={runId} run={run} />;
}

function Loaded({ runId, run }: { runId: string; run: ReturnType<typeof useRun> }) {
  const t = useT();
  const zone = browserZone();
  const strategies = useStrategies();
  const data = run.data;
  const hasChart = data?.chart === true;
  const whole = useMemo<Range | null>(
    () =>
      data
        ? [isoSeconds(data.record.period.start_utc), isoSeconds(data.record.period.end_utc)]
        : null,
    [data],
  );
  // `cached`: the range of the bars drawn, asked again when a bar click dropped a waiting jump, so
  // the jump's load never replaces them and the cache answers it with no load
  // (B6-table-navigation AC-15, AC-27).
  const [request, setRequest] = useState<{ range: Range; cached: boolean } | null>(null);
  const asked = request?.range ?? (whole ? requestRange(whole) : null);
  const chart = useChartRange(
    runId,
    asked?.[0] ?? null,
    asked?.[1] ?? null,
    hasChart && !request?.cached,
  );
  // The range whose answer is drawn: placeholder data is the previous range's.
  const drawnAsk = useRef<Range | null>(null);
  if (chart.data && !chart.isPlaceholderData) drawnAsk.current = asked;
  // A failed range keeps the bars last drawn, so the chart keeps its layout and view (AC-41).
  const lastChart = useRef<{ runId: string; data: Chart } | null>(null);
  if (chart.data) lastChart.current = { runId, data: chart.data };
  const shown =
    chart.data ?? (lastChart.current?.runId === runId ? lastChart.current.data : undefined);
  const trades = useTrades(runId, hasChart);
  const orders = useOrders(runId, hasChart);
  const equity = useEquity(runId, hasChart);

  const failed: { what: Key; query: UseQueryResult }[] = [];
  if (run.isError) failed.push({ what: "what_run", query: run as UseQueryResult });
  if (strategies.isError) failed.push({ what: "what_strategies", query: strategies });
  const chartAnswer = chart.error instanceof ApiError ? chart.error : null;
  // A refused first load replaces the chart; a refused later range keeps it and shows the strip.
  const chartRefused = !shown && (chartAnswer?.status === 422 || chartAnswer?.status === 404);
  if (chart.isError && !chartRefused) failed.push({ what: "what_chart", query: chart });
  if (trades.isError) failed.push({ what: "what_trades", query: trades });
  if (orders.isError) failed.push({ what: "what_orders", query: orders });
  if (equity.isError) failed.push({ what: "what_equity", query: equity });

  const [tab, setTab] = useState<TabId>("trades");
  // The strip's links open a tab and bring it into view (AC-16, AC-30).
  const narrow = useNarrow();
  const [selected, setSelected] = useState<string | null>(null);
  const [jump, setJump] = useState<Jump | null>(null);
  const move = (key: string, to: { trade: number } | { time: number }) => {
    setSelected(key);
    setJump((old) => ({ seq: (old?.seq ?? 0) + 1, ...to }));
    // On a phone the chart sits above the tabs, out of sight from a row.
    if (narrow) document.querySelector('[data-testid="chart-area"]')?.scrollIntoView?.();
  };
  // The trade a bar click or ‹ › went to: the Trades table turns to its page (B6-table-navigation
  // AC-14, AC-25); only a bar click on a wide screen scrolls its row into view (AC-18, AC-26).
  const [reveal, setReveal] = useState<Reveal | null>(null);
  const showTrade = (trade: Trade, scroll: boolean) => {
    setSelected(tradeKey(trade));
    const total = trades.data?.trades.length ?? 0;
    setReveal((old) => ({ seq: (old?.seq ?? 0) + 1, number: trade.number, total, scroll }));
  };
  const openTab = (next: TabId) => {
    setTab(next);
    document.getElementById("run-tabs")?.scrollIntoView?.({ block: "start" });
  };

  return (
    <main className="flex flex-1 flex-col gap-3 p-4">
      {data ? <RunHeader run={data} zone={zone} strategies={strategies} /> : <HeaderSkeleton />}
      {data && <ReusedNote created={data.record.created_utc} zone={zone} />}
      {failed.length > 0 && <ErrorStrip failed={failed} />}
      {data && (
        <WarningStrip
          runId={runId}
          quality={data.quality}
          zone={zone}
          onOpenLog={() => openTab("log")}
        />
      )}
      {data && <RefusedStrip refused={data.refused_orders} />}
      {data && <KeyStats metrics={data.metrics} trades={trades.data?.trades} />}
      {data && !hasChart && <Message>{t("no_chart")}</Message>}
      {data && hasChart && chartRefused && (
        <Message>{chartAnswer?.detail ?? chartAnswer?.message}</Message>
      )}
      {data && hasChart && !chartRefused && whole && (
        <ChartArea
          run={data}
          zone={zone}
          whole={whole}
          chart={shown}
          trades={trades.data?.trades}
          orders={orders.data?.orders}
          equity={equity.data}
          equityFailed={equity.isError}
          onRequest={(range) => setRequest({ range, cached: false })}
          onKeepDrawn={() => {
            const range = drawnAsk.current;
            if (range) setRequest({ range, cached: true });
          }}
          jump={jump}
          onPickTrade={(trade) => {
            showTrade(trade, !narrow);
            setTab("trades");
          }}
          onStepTrade={(trade) => showTrade(trade, false)}
        />
      )}
      {data && <StatsGrid metrics={data.metrics} trades={trades.data?.trades} />}
      {data && (
        <RunTabs
          runId={runId}
          run={data}
          zone={zone}
          tab={tab}
          onOpenTab={openTab}
          selected={selected}
          reveal={reveal}
          onSelectTrade={(r: Trade) => move(tradeKey(r), { trade: r.number })}
          onSelectOrder={(r: OrderRow) => move(orderKey(r), { time: r.time })}
          onSelectSignal={(r: Signal) => move(signalKey(r), { time: isoSeconds(r.time) })}
          onSelectLog={(r: LogRow) => move(logKey(r), { time: isoSeconds(r.time) })}
        />
      )}
      {!data && <ChartSkeleton />}
    </main>
  );
}

function ChartArea({
  run,
  zone,
  whole,
  chart,
  trades,
  orders,
  equity,
  equityFailed,
  onRequest,
  onKeepDrawn,
  jump,
  onPickTrade,
  onStepTrade,
}: {
  run: Run;
  zone: string;
  whole: Range;
  chart: Chart | undefined;
  trades: Trade[] | undefined;
  orders: Orders | undefined;
  equity: Equity | undefined;
  equityFailed: boolean;
  onRequest: (range: Range) => void;
  /** Asks again, from the cache, for the bars drawn (B6-table-navigation AC-15, AC-27). */
  onKeepDrawn: () => void;
  jump: Jump | null;
  /** A chart bar click picked this trade; the chart keeps its view (B6-table-navigation AC-14). */
  onPickTrade: (trade: Trade) => void;
  /** ‹ or › went to this trade, at the press (B6-table-navigation AC-24). */
  onStepTrade: (trade: Trade) => void;
}) {
  const t = useT();
  const handle = useRef<RunChartHandle | null>(null);
  const [visible, setVisible] = useState<Range>(whole);
  // The run opens with the price scale in auto-scale (AC-89).
  const [price, setPrice] = useState<PriceState>({ auto: true, factor: 1 });
  const latest = useRef(visible);
  const loaded = useRef<Range | null>(null);
  loaded.current = chart ? [chart.from, chart.to] : null;
  // Unchecked legend rows; every row starts checked (AC-55).
  const [hidden, setHidden] = useState<ReadonlySet<string>>(new Set());
  const [sheet, setSheet] = useState(false);
  const sheetRef = useRef<HTMLDivElement | null>(null);
  const legendButton = useRef<HTMLButtonElement | null>(null);
  // The phone sheet is modal (7.4): focus moves into it on open and back to the button on close.
  useEffect(() => {
    if (!sheet) return;
    const button = legendButton.current;
    sheetRef.current?.querySelector<HTMLElement>(FOCUSABLE)?.focus();
    return () => button?.focus();
  }, [sheet]);
  const trapTab = (e: React.KeyboardEvent<HTMLDivElement>) => {
    if (e.key === "Escape") return setSheet(false);
    if (e.key !== "Tab") return;
    const items = [...e.currentTarget.querySelectorAll<HTMLElement>(FOCUSABLE)];
    const first = items[0];
    const last = items[items.length - 1];
    if (!first || !last) return;
    const at = document.activeElement;
    if (e.shiftKey && at === first) {
      e.preventDefault();
      last.focus();
    } else if (!e.shiftKey && at === last) {
      e.preventDefault();
      first.focus();
    }
  };
  // The trade the last ‹ ›, or trade row, went to and the view it set; a pan or zoom forgets it.
  // The step and the visible range must be set in one render, or the effect below drops the step.
  const [stepped, setStepped] = useState<Step | null>(null);
  useEffect(() => {
    if (stepped && !unmoved(stepped, visible)) setStepped(null);
  }, [stepped, visible]);
  const ready = chart !== undefined && trades !== undefined;
  const top = highestSeconds(run.record);
  const span = useMemo(() => runSpan(run.record), [run.record]);
  const zoomed = useRef(false);
  const timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  useEffect(() => () => clearTimeout(timer.current), []);

  // A jump to a trade counts as the step to it from the view shown, so a second ‹ › press while
  // it waits counts from that trade (6.11); `onJumped` gives the step the placed view. Any other
  // view change the chart reports while a jump waits dropped that jump (AC-11), and with it the
  // step, which set no view (`B2-run-viewer` AC-62).
  const waiting = useRef(false);
  const startJump = useCallback(
    (target: Target, index: number | null) => {
      const h = handle.current;
      if (!h) return;
      setStepped(index === null ? null : { index, view: latest.current });
      const range = h.jump(target);
      waiting.current = range !== null;
      if (!range) return;
      // The jump's own load replaces the one a view change before it still waits to make (AC-7).
      clearTimeout(timer.current);
      zoomed.current = false;
      onRequest(range);
    },
    [onRequest],
  );
  const onJumped = useCallback((view: Range) => {
    waiting.current = false;
    setStepped((old) => old && { ...old, view });
  }, []);
  const done = useRef<number>(0);
  useEffect(() => {
    if (!jump || !ready || !handle.current || done.current === jump.seq) return;
    done.current = jump.seq;
    if ("trade" in jump) {
      const index = (trades ?? []).findIndex((x) => x.number === jump.trade);
      const trade = trades?.[index];
      if (trade) startJump(tradeTarget(trade, top), index);
    } else startJump(rowTarget(jump.time, top), null);
  }, [jump, ready, trades, top, startJump]);

  // After each zoom change (debounced) and whenever the view leaves the loaded range, load the
  // view with one width either side (AC-27, AC-28, plan 1.7). The rule of AC-9 stays on the server.
  const onRange = useCallback(
    (range: Range, wasZoomed: boolean) => {
      latest.current = range;
      setVisible(range);
      if (waiting.current) {
        waiting.current = false;
        setStepped(null);
      }
      zoomed.current ||= wasZoomed;
      clearTimeout(timer.current);
      timer.current = setTimeout(() => {
        const now = latest.current;
        const have = loaded.current;
        if (have && needsLoad(now, have, zoomed.current)) onRequest(requestRange(now));
        zoomed.current = false;
      }, DEBOUNCE_MS);
    },
    [onRequest],
  );

  const toggle = useCallback((id: string, visible: boolean) => {
    setHidden((old) => {
      const next = new Set(old);
      if (visible) next.delete(id);
      else next.add(id);
      return next;
    });
    handle.current?.setVisible(id, visible);
  }, []);
  const showAll = useCallback(() => {
    for (const id of hidden) handle.current?.setVisible(id, true);
    setHidden(new Set());
  }, [hidden]);
  const hideAll = useCallback(
    (ids: string[]) => {
      for (const id of ids) if (!hidden.has(id)) handle.current?.setVisible(id, false);
      setHidden(new Set(ids));
    },
    [hidden],
  );

  if (!chart || !trades) return <ChartSkeleton />;
  const legend = (extra: { className?: string; onDone?: () => void }) => (
    <Legend
      typeName={run.record.strategy.type}
      elements={chart.elements}
      trades={trades}
      placed={orders ? placedCount(orders) : null}
      hidden={hidden}
      onToggle={toggle}
      onShowAll={showAll}
      onHideAll={hideAll}
      {...extra}
    />
  );
  return (
    <div data-testid="chart-area" className="flex min-h-96 flex-1 flex-col gap-3 md:flex-row">
      <div className="isolate flex min-w-0 flex-1 flex-col overflow-hidden rounded-md border bg-surface max-md:-mx-4 max-md:rounded-none max-md:border-x-0">
        <ChartHeader
          symbol={run.record.instrument.symbol}
          timeframe={chart.timeframe}
          visible={visible}
          whole={whole}
          zone={zone}
          trades={trades}
          timeframes={
            run.record.timeframes?.length
              ? run.record.timeframes.map((x) => x.timeframe)
              : [run.record.timeframe]
          }
          stepped={stepped}
          onStep={(step) => {
            const trade = trades[step.index];
            if (!trade) return;
            startJump(tradeTarget(trade, top), step.index);
            onStepTrade(trade);
          }}
          price={price}
          onView={(range) => handle.current?.setVisibleRange(range)}
          onWhole={() => handle.current?.setVisibleRange(whole, { resetPrice: true })}
          onAuto={() => handle.current?.autoScale()}
          legend={
            <Button
              variant="outline"
              className="h-11 md:hidden"
              aria-haspopup="dialog"
              ref={legendButton}
              onClick={() => setSheet(true)}
            >
              {t("legend")}
            </Button>
          }
        />
        {trades.length === 0 && <p className="px-3 py-2 text-sm">{t("no_trades")}</p>}
        <RunChart
          handle={handle}
          chart={chart}
          trades={trades}
          orders={orders}
          equity={equity}
          zone={zone}
          digits={run.record.instrument.digits}
          initialRange={whole}
          runBars={span}
          onVisibleRangeChange={onRange}
          onPriceScaleChange={setPrice}
          onJumped={onJumped}
          onTradeClick={(index) => {
            const trade = trades[index];
            if (!trade) return;
            // The step from the view shown, as a row click makes, but with no jump: ‹ › then count
            // from this trade while the view stays (plan 1.6, AC-15, AC-16). The chart dropped a
            // waiting jump, so its load must neither clear this step nor set its view, nor replace
            // the bars of the kept view: they are asked again, or loaded as after a pan when they
            // don't cover it (AC-27, B2-run-viewer AC-28).
            if (waiting.current) {
              waiting.current = false;
              const have = loaded.current;
              const now = latest.current;
              if (have && needsLoad(now, have, false)) onRequest(requestRange(now));
              else onKeepDrawn();
            }
            setStepped({ index, view: latest.current });
            onPickTrade(trade);
          }}
        />
        {equity && equity.time.length === 0 && !equityFailed && (
          <p className="border-t px-3 py-2 text-sm">{t("no_equity")}</p>
        )}
      </div>
      {legend({ className: "hidden w-64 shrink-0 self-start md:flex" })}
      {sheet && (
        <div className="fixed inset-0 z-30 flex flex-col justify-end bg-black/40 md:hidden">
          <div
            role="dialog"
            aria-modal="true"
            aria-label={t("legend")}
            ref={sheetRef}
            onKeyDown={trapTab}
            className="max-h-[85vh] overflow-y-auto overscroll-contain rounded-t-xl bg-surface shadow-[0_12px_32px_rgba(0,0,0,.24)]"
          >
            {legend({ className: "rounded-none border-0", onDone: () => setSheet(false) })}
          </div>
        </div>
      )}
    </div>
  );
}
