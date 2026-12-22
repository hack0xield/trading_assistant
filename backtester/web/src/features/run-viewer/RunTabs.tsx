import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import type { RunStream } from "@/api/live";
import {
  type DriftRow,
  type Order,
  type Run,
  refreshTables,
  type Signal,
  type Trade,
  useLogPage,
  useOrdersPage,
  useSignalsPage,
  useTradesPage,
} from "@/api/queries";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { useT } from "@/lib/i18n";
import { BreakdownTab } from "./BreakdownTab";
import { DriftTab } from "./DriftTab";
import { type LogRow, LogTab } from "./LogTab";
import { type OrderRow, OrdersTable } from "./OrdersTable";
import { pageOffset } from "./Pager";
import { RunDetails } from "./RunDetails";
import { SignalsTable } from "./SignalsTable";
import { TradesTable } from "./TradesTable";

export type TabId = "trades" | "orders" | "signals" | "log" | "breakdown" | "drift" | "details";

/** True below 768 px, where tables become two-line rows (AC-37). */
export function useNarrow(): boolean {
  const query = "(max-width: 767px)";
  const [narrow, setNarrow] = useState(() => window.matchMedia?.(query).matches ?? false);
  useEffect(() => {
    const m = window.matchMedia?.(query);
    if (!m) return;
    const on = () => setNarrow(m.matches);
    m.addEventListener("change", on);
    return () => m.removeEventListener("change", on);
  }, []);
  return narrow;
}

type Paged = "trades" | "orders" | "signals";

/** A trade to turn the Trades table to, `total` the run's trade count; a new `seq` asks again.
 * `scroll` brings its row into view once its page shows (B6-table-navigation AC-18, plan 1.7). */
export type Reveal = { seq: number; number: number; total: number; scroll: boolean };

/** A running run's update stream: its `version` grows with each update, `counts` are its tables'
 * row counts (B3-live-view D-1). */
export type LiveTables = { version: number; counts: RunStream["counts"] };

const muted = "font-normal text-muted-foreground tabular-nums";

/** Trades · Orders · Signals · Log · Breakdown · Drift (live and signal runs) · Run details under the chart (AC-20). Trades open first; the
 * selected row's key highlights its row in the tab that has it (AC-26, AC-27). */
export function RunTabs({
  runId,
  run,
  zone,
  tab,
  onOpenTab,
  selected,
  reveal,
  onSelectTrade,
  onSelectOrder,
  onSelectSignal,
  onSelectLog,
  onSelectDrift,
  onCheckDrift,
  newest = false,
  live = null,
}: {
  runId: string;
  run: Run;
  zone: string;
  tab: TabId;
  onOpenTab: (tab: TabId) => void;
  selected?: string | null;
  reveal?: Reveal | null;
  onSelectTrade?: (row: Trade) => void;
  onSelectOrder?: (row: OrderRow) => void;
  onSelectSignal?: (row: Signal) => void;
  onSelectLog?: (row: LogRow) => void;
  onSelectDrift?: (row: DriftRow) => void;
  /** The Check drift button was pressed (B3-drift-check AC-3). */
  onCheckDrift?: () => void;
  /** A live or signal run's tables open newest first (B3-live-view AC-4, D-5). */
  newest?: boolean;
  /** Set while a stream reports the run: its counts replace the tables' totals (AC-3). */
  live?: LiveTables | null;
}) {
  const t = useT();
  const narrow = useNarrow();
  const digits = run.record.instrument.digits ?? 0; // null only for a run with no price
  const first: Order = newest ? "desc" : "asc";
  const [views, setViews] = useState<Record<Paged, { offset: number; order: Order }>>({
    trades: { offset: 0, order: first },
    orders: { offset: 0, order: first },
    signals: { offset: 0, order: first },
  });
  // An update reloads the first page of each table shown newest first; the rest keep their rows.
  const client = useQueryClient();
  const seenVersion = useRef(live?.version ?? 0);
  const version = live?.version;
  useEffect(() => {
    if (version === undefined || version === seenVersion.current) return;
    seenVersion.current = version;
    refreshTables(client, runId);
  }, [client, runId, version]);
  const page = (key: Paged) => (offset: number) =>
    setViews((old) => ({ ...old, [key]: { ...old[key], offset } }));
  /** A flip shows the first page of the new order and touches nothing else (AC-10, AC-12). */
  const flip = (key: Paged) => () =>
    setViews((old) => ({
      ...old,
      [key]: { offset: 0, order: old[key].order === "asc" ? "desc" : "asc" },
    }));
  // A new reveal turns Trades to the page holding its trade in the table's order (AC-14, AC-25).
  const turned = useRef(0);
  useEffect(() => {
    if (!reveal || reveal.seq === turned.current) return;
    turned.current = reveal.seq;
    setViews((old) => ({
      ...old,
      trades: { ...old.trades, offset: pageOffset(reveal.number, reveal.total, old.trades.order) },
    }));
  }, [reveal]);
  // Kept here, not in the table, so a row scrolls once even when its tab mounts again.
  const scrolled = useRef(0);
  const scrollTo = reveal?.scroll && reveal.seq !== scrolled.current ? reveal : null;
  const trades = useTradesPage(runId, views.trades.offset, views.trades.order);
  const orders = useOrdersPage(runId, views.orders.offset, views.orders.order);
  const signals = useSignalsPage(runId, views.signals.offset, views.signals.order);
  // Each table's total, kept across orders: it is the same in both (B6-table-navigation AC-3), so a
  // flipped page still loading keeps its count, bars and height (B6-one-paint D-4).
  const [known, setKnown] = useState<{ runId: string } & Partial<Record<Paged, number>>>({ runId });
  const arrived = {
    trades: trades.data?.total,
    orders: orders.data?.total,
    signals: signals.data?.total,
  };
  const held = known.runId === runId ? known : { runId };
  if (
    held !== known ||
    (["trades", "orders", "signals"] as const).some(
      (k) => arrived[k] !== undefined && arrived[k] !== held[k],
    )
  )
    setKnown({
      runId,
      trades: arrived.trades ?? held.trades,
      orders: arrived.orders ?? held.orders,
      signals: arrived.signals ?? held.signals,
    });
  const total = (k: Paged) => live?.counts[k] ?? arrived[k] ?? held[k];
  const logPage = useLogPage(runId, "info", 0, first);
  const counts = live?.counts.log ?? logPage.data?.counts;
  const logTotal = counts ? counts.info + counts.warning + counts.error : undefined;
  // Live and signal runs only (B3-drift-check AC-1).
  const drifts = run.record.mode === "live" || run.record.mode === "signal";
  const tabs: [TabId, string, number | undefined][] = [
    ["trades", t("tab_trades"), total("trades")],
    ["orders", t("tab_orders"), total("orders")],
    ["signals", t("tab_signals"), total("signals")],
    ["log", t("tab_log"), logPage.data?.recorded === false ? undefined : logTotal],
    ["breakdown", t("tab_breakdown"), undefined],
    ...(drifts ? [["drift", t("tab_drift"), undefined] as [TabId, string, undefined]] : []),
    ["details", t("tab_details"), undefined],
  ];
  return (
    <Tabs
      id="run-tabs"
      value={tab}
      onValueChange={(v) => onOpenTab(v as TabId)}
      className="rounded-md border bg-surface"
    >
      <div className="overflow-x-auto px-3 pt-2">
        <TabsList variant="line" aria-label={t("tabs_label")} className="h-auto gap-3 pb-2">
          {tabs.map(([id, label, n]) => (
            <TabsTrigger key={id} value={id} className="flex-none px-1 max-md:h-11 max-md:px-2">
              {label}
              {n !== undefined && <span className={muted}>{n.toLocaleString("en-US")}</span>}
              {id === "log" && counts && counts.warning > 0 && (
                <span className={muted}>⚠ {counts.warning}</span>
              )}
              {id === "log" && counts && counts.error > 0 && (
                <span className={muted}>✕ {counts.error}</span>
              )}
            </TabsTrigger>
          ))}
        </TabsList>
      </div>
      <TabsContent value="trades">
        <TradesTable
          page={trades}
          total={total("trades")}
          offset={views.trades.offset}
          onPage={page("trades")}
          order={views.trades.order}
          onFlip={flip("trades")}
          zone={zone}
          digits={digits}
          narrow={narrow}
          onSelect={(r) => onSelectTrade?.(r)}
          selected={selected}
          onOpenTab={onOpenTab}
          scrollTo={scrollTo}
          onScrolled={(seq) => {
            scrolled.current = seq;
          }}
        />
      </TabsContent>
      <TabsContent value="orders">
        <OrdersTable
          page={orders}
          total={total("orders")}
          offset={views.orders.offset}
          onPage={page("orders")}
          order={views.orders.order}
          onFlip={flip("orders")}
          zone={zone}
          digits={digits}
          narrow={narrow}
          onSelect={(r) => onSelectOrder?.(r)}
          selected={selected}
        />
      </TabsContent>
      <TabsContent value="signals">
        <SignalsTable
          page={signals}
          total={total("signals")}
          offset={views.signals.offset}
          onPage={page("signals")}
          order={views.signals.order}
          onFlip={flip("signals")}
          zone={zone}
          digits={digits}
          narrow={narrow}
          onSelect={(r) => onSelectSignal?.(r)}
          selected={selected}
        />
      </TabsContent>
      <TabsContent value="log">
        <LogTab
          runId={runId}
          zone={zone}
          narrow={narrow}
          selected={selected}
          onSelect={(r) => onSelectLog?.(r)}
          sort={first}
          counts={live?.counts.log}
        />
      </TabsContent>
      <TabsContent value="breakdown">
        <BreakdownTab runId={runId} />
      </TabsContent>
      {drifts && (
        <TabsContent value="drift">
          <DriftTab
            runId={runId}
            zone={zone}
            digits={digits}
            narrow={narrow}
            selected={selected}
            onSelect={(r) => onSelectDrift?.(r)}
            onCheck={() => onCheckDrift?.()}
          />
        </TabsContent>
      )}
      <TabsContent value="details">
        <RunDetails run={run} zone={zone} narrow={narrow} />
      </TabsContent>
    </Tabs>
  );
}
