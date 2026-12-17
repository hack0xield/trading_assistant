import { type UseQueryResult, useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useParams } from "react-router";
import { useRunStream } from "@/api/live";
import {
  ApiError,
  type Chart,
  type DriftRow,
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
  wholeRange,
} from "@/chart/range";
import { Button, buttonVariants } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { type Key, useT } from "@/lib/i18n";
import { isRunId } from "@/lib/runId";
import { browserZone, isoSeconds } from "@/lib/time";
import { ChartHeader } from "./ChartHeader";
import { driftKey, driftTime } from "./DriftTab";
import { KeyStats, type LiveStats, StatsGrid } from "./KeyStats";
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

/** `✕ Failed: <error>` under the meta line of a failed live or signal run (AC-15). */
function FailedStrip({ error }: { error: string | null }) {
  const t = useT();
  return (
    <div
      role="alert"
      data-testid="failed-strip"
      className="rounded-md bg-error-bg px-3 py-2 text-sm break-words text-error"
    >
      {error ? t("failed_strip", { error }) : t("status_failed")}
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
  // Held: the page asks for nothing on its own after it loads (B3-live-view AC-8).
  const strategies = useStrategies(true);
  const data = run.data;
  const hasChart = data?.chart === true;
  // A live or signal run that is running updates over its stream (AC-8); each update reloads what
  // the page shows (D-1).
  const mode = data?.record.mode;
  const isLive = mode === "live" || mode === "signal";
  const running = isLive && data?.record.status === "running";
  const stream = useRunStream(runId, running);
  // The period grows with the run: the stream's end reaches the chart before the run's own reload.
  const streamEnd = running && stream.state ? isoSeconds(stream.state.end_utc) : null;
  const whole = useMemo<Range | null>(
    () => (data ? wholeRange(data.record, streamEnd) : null),
    [data, streamEnd],
  );
  // A live or signal run with no bar yet shows the chart area's Empty state and asks for no chart
  // (live-start AC-12, AC-14). After its first bar it stays until the chart and trades answered,
  // so the page turns into the normal view in one paint (AC-13, `react-spa` rule 11).
  const noBar = isLive && data?.record.bars.count === 0;
  const chartOn = hasChart && !noBar;
  // The range the chart asks for; a held answer comes from the cache with no request
  // (B6-one-paint Constraint 1.3, B6-table-navigation AC-15, AC-27).
  const [request, setRequest] = useState<Range | null>(null);
  const opening = useMemo(() => (whole ? requestRange(whole) : null), [whole]);
  const asked = request ?? opening;
  const chart = useChartRange(runId, asked?.[0] ?? null, asked?.[1] ?? null, chartOn);
  // Observes the opening answer for the whole visit, so it is never dropped and Whole run lands
  // on it with no request (B6-one-paint AC-7, Constraint 1.3).
  useChartRange(runId, opening?.[0] ?? null, opening?.[1] ?? null, chartOn);
  // The range whose answer is drawn: placeholder data is the previous range's.
  const drawnAsk = useRef<Range | null>(null);
  if (chart.data && !chart.isPlaceholderData) drawnAsk.current = asked;
  // Puts the request back on the drawn answer, held, so a dropped jump's or view change's answer
  // is never drawn and its failed load's strip goes (B6-one-paint AC-12–AC-14).
  const keepDrawn = useCallback(() => {
    const range = drawnAsk.current;
    if (range) setRequest(range);
  }, []);
  // A failed range keeps the bars last drawn, so the chart keeps its layout and view (AC-41).
  const lastChart = useRef<{ runId: string; data: Chart } | null>(null);
  if (chart.data) lastChart.current = { runId, data: chart.data };
  const shown =
    chart.data ?? (lastChart.current?.runId === runId ? lastChart.current.data : undefined);
  const trades = useTrades(runId, hasChart);
  const orders = useOrders(runId, hasChart);
  const equity = useEquity(runId, hasChart);
  const emptyHeld = useRef(false);
  const empty =
    noBar ||
    (emptyHeld.current &&
      !chart.isError &&
      (!chart.data || chart.isPlaceholderData || !trades.data));
  emptyHeld.current = empty;
  const ended = !running || (stream.state !== null && stream.state.status !== "running");

  const [loadedAt] = useState(() => new Date());
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (!running) return;
    const timer = setInterval(() => setNow(Date.now()), 60_000);
    return () => clearInterval(timer);
  }, [running]);
  const liveStats: LiveStats | undefined =
    running && data
      ? {
          position: data.position,
          openPositions: data.open_positions,
          digits: data.record.instrument.digits ?? 0, // null: refused before it resolved, no price
          runningMinutes: Math.max(
            0,
            Math.floor(
              (now - Date.parse(data.record.live?.started_utc ?? data.record.period.start_utc)) /
                60000,
            ),
          ),
        }
      : undefined;
  const failedRun =
    isLive && (data?.record.status === "failed" || stream.state?.status === "failed");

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
      {data ? (
        <RunHeader
          run={data}
          zone={zone}
          strategies={strategies}
          live={
            isLive
              ? {
                  connection: stream.connection,
                  state: stream.state,
                  updatedAt: stream.updatedAt ?? loadedAt,
                }
              : undefined
          }
        />
      ) : (
        <HeaderSkeleton />
      )}
      {data && failedRun && (
        <FailedStrip error={data.record.live?.error ?? stream.state?.error ?? null} />
      )}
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
      {data && <KeyStats metrics={data.metrics} trades={trades.data?.trades} live={liveStats} />}
      {data && empty && whole && <NoBarArea run={data} whole={whole} zone={zone} ended={ended} />}
      {data && !empty && !hasChart && <Message>{t("no_chart")}</Message>}
      {data && !empty && hasChart && chartRefused && (
        <Message>{chartAnswer?.detail ?? chartAnswer?.message}</Message>
      )}
      {data && !empty && hasChart && !chartRefused && whole && (
        <ChartArea
          runId={runId}
          run={data}
          version={running ? stream.version : null}
          zone={zone}
          whole={whole}
          chart={shown}
          trades={trades.data?.trades}
          orders={orders.data?.orders}
          equity={equity.data}
          equityFailed={equity.isError}
          onRequest={setRequest}
          onKeepDrawn={keepDrawn}
          jump={jump}
          onPickTrade={(trade) => {
            showTrade(trade, !narrow);
            setTab("trades");
          }}
          onStepTrade={(trade) => showTrade(trade, false)}
        />
      )}
      {data && <StatsGrid metrics={data.metrics} trades={trades.data?.trades} live={liveStats} />}
      {data && (
        <RunTabs
          key={runId}
          runId={runId}
          newest={isLive}
          live={
            isLive && stream.state ? { version: stream.version, counts: stream.state.counts } : null
          }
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
          onSelectDrift={(r: DriftRow) => {
            const time = driftTime(r);
            if (time !== null) move(driftKey(r), { time });
          }}
        />
      )}
      {!data && <ChartSkeleton />}
    </main>
  );
}

/** The chart area of a live or signal run with no bar: the chart header with its controls
 * disabled, and the Empty state of `DESIGN.md` States: waiting for the first bar while running, no
 * bars once ended (live-start AC-12, AC-14). */
function NoBarArea({
  run,
  whole,
  zone,
  ended,
}: {
  run: Run;
  whole: Range;
  zone: string;
  ended: boolean;
}) {
  const t = useT();
  const nothing = () => {};
  return (
    <div
      data-testid="chart-empty"
      className="flex min-h-96 flex-1 flex-col overflow-hidden rounded-md border bg-surface max-md:-mx-4 max-md:rounded-none max-md:border-x-0"
    >
      <fieldset disabled className="contents">
        <ChartHeader
          symbol={run.record.instrument.symbol}
          timeframe={run.record.timeframe}
          visible={whole}
          whole={whole}
          zone={zone}
          trades={[]}
          timeframes={
            run.record.timeframes?.length
              ? run.record.timeframes.map((x) => x.timeframe)
              : [run.record.timeframe]
          }
          stepped={null}
          onStep={nothing}
          price={{ auto: true, factor: 1 }}
          onView={nothing}
          onWhole={nothing}
          onAuto={nothing}
        />
      </fieldset>
      <div
        role="status"
        className="flex flex-1 flex-col items-center justify-center gap-1 px-4 py-10 text-center"
      >
        <p className="text-sm font-medium">{t(ended ? "no_bar_ended_title" : "no_bar_title")}</p>
        <p className="text-sm text-muted-foreground">
          {t(ended ? "no_bar_ended_line" : "no_bar_line")}
        </p>
      </div>
    </div>
  );
}

function ChartArea({
  runId,
  run,
  version,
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
  runId: string;
  run: Run;
  /** The update stream's version while the run is running, else null (B3-live-view AC-1). */
  version: number | null;
  zone: string;
  whole: Range;
  chart: Chart | undefined;
  trades: Trade[] | undefined;
  orders: Orders | undefined;
  equity: Equity | undefined;
  equityFailed: boolean;
  onRequest: (range: Range) => void;
  /** Asks again, from the cache, for the bars drawn: every drop of a waiting jump or view change
   * (B6-table-navigation AC-15, AC-27, B6-one-paint AC-12). */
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
  // A Whole run, − or + waits for its answer; the header counts − and + from its view
  // (B6-one-paint AC-6, AC-9). Like a jump's, any other view change reported meanwhile dropped it.
  const changing = useRef(false);
  const [pendingView, setPendingView] = useState<Range | null>(null);
  /** Forgets a waiting jump, with its step, or a waiting view change; says whether one waited. */
  const dropWaiting = useCallback(() => {
    const was = waiting.current || changing.current;
    if (waiting.current) {
      waiting.current = false;
      setStepped(null);
    }
    if (changing.current) {
      changing.current = false;
      setPendingView(null);
    }
    return was;
  }, []);
  const startJump = useCallback(
    (target: Target, index: number | null) => {
      const h = handle.current;
      if (!h) return;
      const dropped = dropWaiting();
      setStepped(index === null ? null : { index, view: latest.current });
      const range = h.jump(target);
      waiting.current = range !== null;
      if (!range) {
        // The dropped jump's or view change's answer is never drawn (B6-one-paint AC-13).
        if (dropped) onKeepDrawn();
        return;
      }
      // The jump's own load replaces the one a view change before it still waits to make (AC-7).
      // A zoom before it still counts if the jump is dropped (B6-one-paint AC-12, 6.8).
      clearTimeout(timer.current);
      onRequest(range);
    },
    [onRequest, onKeepDrawn, dropWaiting],
  );
  /** Whole run, − or +: waits for the answer to its view's range and lands once (B6-one-paint
   * AC-6, D-2). It drops a waiting jump or view change (AC-8); the view shown moves nothing
   * (AC-11), and a change dropped for it is never drawn (AC-13). */
  const startView = (range: Range, opts?: { resetPrice?: boolean }): boolean => {
    const h = handle.current;
    if (!h) return false;
    const dropped = dropWaiting();
    changing.current = true;
    setPendingView(range);
    // A change whose answer is drawn lands inside `view`, through `onViewed`.
    const asked = h.view(range, opts);
    if (asked === null) {
      changing.current = false;
      setPendingView(null);
      if (dropped) onKeepDrawn();
      return false;
    }
    clearTimeout(timer.current);
    onRequest(asked);
    return true;
  };
  // A running run's chart follows its newest bar only while the view includes it (B3-live-view
  // AC-5, AC-6): `following` is set by each view the chart reports, never by new data.
  const client = useQueryClient();
  const newest = run.record.bars.last_utc ? isoSeconds(run.record.bars.last_utc) : null;
  const newestRef = useRef(newest);
  newestRef.current = newest;
  const following = useRef(true);
  const [behind, setBehind] = useState(false);
  /** The newest bar at the right edge, at the span of the view shown. */
  const showLatest = (): boolean => {
    const width = latest.current[1] - latest.current[0];
    return startView([Math.max(whole[0], Math.round(whole[1] - width)), whole[1]]);
  };
  // On each update of the run the chart loads its range again (D-1, 1.4 (a)): a following view
  // moves to the new end and lands once on its answer; any other view keeps its range and takes
  // the new bars. A waiting jump is the admin's last action and is not dropped.
  const reload = version === null ? null : `${version}:${whole[1]}`;
  const reloaded = useRef(reload);
  const reloadNow = useRef(() => {});
  reloadNow.current = () => {
    if (waiting.current || !chart) return;
    if (following.current && showLatest()) return;
    void client.invalidateQueries(
      { queryKey: ["chart", runId, chart.from, chart.to], exact: true },
      { cancelRefetch: false },
    );
  };
  useEffect(() => {
    if (reloaded.current === reload) return;
    reloaded.current = reload;
    if (reload !== null) reloadNow.current();
  }, [reload]);
  // A placed jump stands on the answer to its own range, so the range change it reports right
  // after loads nothing (B6-one-paint AC-3, D-1).
  const landed = useRef(false);
  const onJumped = useCallback((view: Range) => {
    waiting.current = false;
    landed.current = true;
    setStepped((old) => old && { ...old, view });
  }, []);
  // A landed Whole run, − or + stands on the answer to its own range, as a jump does.
  const onViewed = useCallback(() => {
    changing.current = false;
    landed.current = true;
    setPendingView(null);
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
      // A pan or zoom's view in whole seconds, so − and + halve and double it exactly and + then −
      // finds its answer held (B6-one-paint 6.6); a landed view is exact already.
      const view: Range = landed.current ? range : [Math.round(range[0]), Math.round(range[1])];
      latest.current = view;
      setVisible(view);
      const atLatest = newestRef.current === null || view[1] >= newestRef.current;
      following.current = atLatest;
      setBehind(!atLatest);
      // A pan or zoom while a jump or view change waits dropped it: the request goes back to the
      // drawn answer, so the dropped one is never drawn and its error strip goes, and the pan
      // rule below loads the view if it needs bars (B6-one-paint AC-12–AC-14).
      if (dropWaiting()) onKeepDrawn();
      clearTimeout(timer.current);
      if (landed.current) {
        // Also forgets a zoom made before the jump: its view is gone.
        landed.current = false;
        zoomed.current = false;
        return;
      }
      zoomed.current ||= wasZoomed;
      timer.current = setTimeout(() => {
        const now = latest.current;
        const have = loaded.current;
        if (have && needsLoad(now, have, zoomed.current)) onRequest(requestRange(now));
        zoomed.current = false;
      }, DEBOUNCE_MS);
    },
    [onRequest, onKeepDrawn, dropWaiting],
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
          waiting={pendingView}
          onView={(range) => startView(range)}
          onWhole={() => startView(whole, { resetPrice: true })}
          onAuto={() => handle.current?.autoScale()}
          onFollow={version !== null && behind ? showLatest : undefined}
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
          digits={run.record.instrument.digits ?? 0}
          initialRange={whole}
          runBars={span}
          onVisibleRangeChange={onRange}
          onPriceScaleChange={setPrice}
          onJumped={onJumped}
          onViewed={onViewed}
          onTradeClick={(index) => {
            const trade = trades[index];
            if (!trade) return;
            // The step from the view shown, as a row click makes, but with no jump: ‹ › then count
            // from this trade while the view stays (plan 1.6, AC-15, AC-16). The chart dropped a
            // waiting jump, so its load must neither clear this step nor set its view, nor replace
            // the bars of the kept view: they are asked again, or loaded as after a pan when they
            // don't cover it (AC-27, B2-run-viewer AC-28).
            // A zoom since the drawn bars, before ‹ ›, counts as a pan's does (B6-one-paint AC-12).
            if (waiting.current || changing.current) {
              waiting.current = false;
              changing.current = false;
              setPendingView(null);
              clearTimeout(timer.current);
              onKeepDrawn();
              const have = loaded.current;
              const now = latest.current;
              if (have && needsLoad(now, have, zoomed.current)) onRequest(requestRange(now));
              zoomed.current = false;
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
