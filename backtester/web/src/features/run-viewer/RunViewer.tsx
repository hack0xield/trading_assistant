import type { UseQueryResult } from "@tanstack/react-query";
import { useParams } from "react-router";
import { ApiError, retry, useChart, useRun, useTrades } from "@/api/queries";
import { RunChart } from "@/chart/RunChart";
import { Button } from "@/components/ui/button";
import { browserZone } from "@/lib/time";
import { RunHeader } from "./RunHeader";

function Message({ children }: { children: React.ReactNode }) {
  return (
    <p aria-live="polite" className="px-4 py-6 text-sm break-words">
      {children}
    </p>
  );
}

function errorStatus(error: unknown): string {
  return error instanceof ApiError && error.status !== null ? String(error.status) : "no answer";
}

/** `Could not load run …` with a Retry that repeats only the failed requests (AC-31). */
function LoadError({ runId, failed }: { runId: string; failed: UseQueryResult[] }) {
  return (
    <div role="alert" className="flex flex-wrap items-center gap-3 px-4 py-6 text-sm">
      <span className="break-words">
        Could not load run {runId}: {errorStatus(failed[0]?.error)}
      </span>
      <Button variant="outline" size="sm" onClick={() => retry(failed)}>
        Retry
      </Button>
    </div>
  );
}

/** The run at `/runs/:runId` (B1-minimal-chart AC-23, AC-27, AC-29–AC-32). */
export function RunViewer() {
  const runId = useParams().runId ?? "";
  const zone = browserZone();
  const run = useRun(runId);
  const hasChart = run.data?.chart === true;
  const chart = useChart(runId, hasChart);
  const trades = useTrades(runId, hasChart);

  if (run.isPending && !run.isError) return <Message>Loading run {runId}…</Message>;
  if (run.isError) {
    if (run.error instanceof ApiError && run.error.status === 404) {
      return <Message>Run {runId} not found.</Message>;
    }
    return <LoadError runId={runId} failed={[run]} />;
  }
  return (
    <main className="flex min-h-svh flex-col">
      <RunHeader run={run.data} zone={zone} />
      <ChartArea
        runId={runId}
        hasChart={hasChart}
        chart={chart}
        trades={trades}
        zone={zone}
        digits={run.data.record.instrument.digits}
      />
    </main>
  );
}

function ChartArea({
  runId,
  hasChart,
  chart,
  trades,
  zone,
  digits,
}: {
  runId: string;
  hasChart: boolean;
  chart: ReturnType<typeof useChart>;
  trades: ReturnType<typeof useTrades>;
  zone: string;
  digits: number;
}) {
  if (!hasChart) {
    return <Message>This run was stored before charts; run it again to chart it.</Message>;
  }
  const chartAnswer = chart.error instanceof ApiError ? chart.error : null;
  if (chartAnswer?.status === 422 || chartAnswer?.status === 404) {
    return <Message>{chartAnswer.detail ?? chartAnswer.message}</Message>;
  }
  const failed = [chart, trades].filter((q) => q.isError) as UseQueryResult[];
  if (failed.length) return <LoadError runId={runId} failed={failed} />;
  if (!chart.data || !trades.data) return <Message>Loading run {runId}…</Message>;
  return (
    <div data-testid="chart-area" className="flex flex-1 flex-col">
      {trades.data.trades.length === 0 && <Message>No trades in this run.</Message>}
      <RunChart chart={chart.data} trades={trades.data.trades} zone={zone} digits={digits} />
    </div>
  );
}
