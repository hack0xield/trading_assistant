import { useEffect, useState } from "react";
import {
  type Run,
  type Signal,
  type Trade,
  useLogPage,
  useOrdersPage,
  useSignalsPage,
  useTradesPage,
} from "@/api/queries";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { useT } from "@/lib/i18n";
import { type LogRow, LogTab } from "./LogTab";
import { type OrderRow, OrdersTable } from "./OrdersTable";
import { RunDetails } from "./RunDetails";
import { SignalsTable } from "./SignalsTable";
import { TradesTable } from "./TradesTable";

export type TabId = "trades" | "orders" | "signals" | "log" | "details";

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

const muted = "font-normal text-muted-foreground tabular-nums";

/** Trades · Orders · Signals · Log · Run details under the chart (AC-20). Trades open first; the
 * selected row's key highlights its row in the tab that has it (AC-26, AC-27). */
export function RunTabs({
  runId,
  run,
  zone,
  tab,
  onOpenTab,
  selected,
  onSelectTrade,
  onSelectOrder,
  onSelectSignal,
  onSelectLog,
}: {
  runId: string;
  run: Run;
  zone: string;
  tab: TabId;
  onOpenTab: (tab: TabId) => void;
  selected?: string | null;
  onSelectTrade?: (row: Trade) => void;
  onSelectOrder?: (row: OrderRow) => void;
  onSelectSignal?: (row: Signal) => void;
  onSelectLog?: (row: LogRow) => void;
}) {
  const t = useT();
  const narrow = useNarrow();
  const digits = run.record.instrument.digits;
  const [offsets, setOffsets] = useState({ trades: 0, orders: 0, signals: 0 });
  const page = (key: keyof typeof offsets) => (offset: number) =>
    setOffsets((old) => ({ ...old, [key]: offset }));
  const trades = useTradesPage(runId, offsets.trades);
  const orders = useOrdersPage(runId, offsets.orders);
  const signals = useSignalsPage(runId, offsets.signals);
  const logPage = useLogPage(runId, "info", 0);
  const counts = logPage.data?.counts;
  const logTotal = counts ? counts.info + counts.warning + counts.error : undefined;
  const tabs: [TabId, string, number | undefined][] = [
    ["trades", t("tab_trades"), trades.data?.total],
    ["orders", t("tab_orders"), orders.data?.total],
    ["signals", t("tab_signals"), signals.data?.total],
    ["log", t("tab_log"), logPage.data?.recorded === false ? undefined : logTotal],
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
          offset={offsets.trades}
          onPage={page("trades")}
          zone={zone}
          digits={digits}
          narrow={narrow}
          onSelect={(r) => onSelectTrade?.(r)}
          selected={selected}
          onOpenTab={onOpenTab}
        />
      </TabsContent>
      <TabsContent value="orders">
        <OrdersTable
          page={orders}
          offset={offsets.orders}
          onPage={page("orders")}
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
          offset={offsets.signals}
          onPage={page("signals")}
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
        />
      </TabsContent>
      <TabsContent value="details">
        <RunDetails run={run} zone={zone} />
      </TabsContent>
    </Tabs>
  );
}
