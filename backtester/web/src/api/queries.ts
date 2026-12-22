import {
  keepPreviousData,
  type QueryClient,
  queryOptions,
  type UseQueryResult,
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import { useEffect, useRef } from "react";
import { useNavigate } from "react-router";
import { api } from "./client";
import type { components } from "./schema";

export type Run = components["schemas"]["RunOut"];
export type Trade = components["schemas"]["TradeOut"];
export type Strategies = components["schemas"]["StrategiesOut"];
export type RunRow = components["schemas"]["RunRowOut"];
export type Chart = components["schemas"]["ChartOut"];
export type LogPage = components["schemas"]["LogOut"];
export type Signal = components["schemas"]["SignalOut"];
export type Prices = components["schemas"]["PricesOut"];
export type PriceSymbol = components["schemas"]["SymbolOut"];
export type StrategyType = components["schemas"]["StrategyTypeOut"];
export type Job = components["schemas"]["JobOut"];
export type Drift = components["schemas"]["DriftOut"];
export type Breakdown = components["schemas"]["BreakdownOut"];
export type DriftRow = components["schemas"]["DriftRowOut"];
export type JobStatus = "queued" | "running" | "done" | "failed" | "cancelled";
export type MtAccount = {
  login: number;
  server: string;
  trade_mode: string;
  margin_mode: string;
  leverage: number;
  currency: string;
  balance: number;
  equity: number;
};
const START_LIVE_MS = 120_000;
const STOP_RUN_MS = 10_000;
type StopAnswer = components["schemas"]["StopOut"];
export type LogLevel = "info" | "warning" | "error";

/** An answer that is not 2xx (`status`), or no answer at all (`status` null). */
export class ApiError extends Error {
  constructor(
    readonly status: number | null,
    readonly detail: string | null,
  ) {
    super(status === null ? "no answer" : `HTTP ${status}`);
  }
}

type Answer<T> = { data?: T; error?: unknown; response: Response };

async function answer<T>(request: () => Promise<Answer<T>>): Promise<T> {
  let r: Answer<T>;
  try {
    r = await request();
  } catch {
    throw new ApiError(null, null);
  }
  if (!r.response.ok || r.data === undefined) {
    const detail = (r.error as { detail?: unknown } | undefined)?.detail;
    throw new ApiError(r.response.status, typeof detail === "string" ? detail : null);
  }
  return r.data;
}

const path = (runId: string) => ({ params: { path: { run_id: runId } } });

/** `enabled` is false for an ID that is not a run ID: no request goes out (AC-42). */
export function useRun(runId: string, enabled = true) {
  return useQuery({
    queryKey: ["run", runId],
    staleTime: Number.POSITIVE_INFINITY,
    queryFn: () => answer(() => api.GET("/api/v1/runs/{run_id}", path(runId))),
    enabled,
  });
}

/** Limit and stop orders as columns (AC-7, AC-32); they may fail without taking the chart down. */
export function useOrders(runId: string, enabled: boolean) {
  return useQuery({
    queryKey: ["orders", runId],
    staleTime: Number.POSITIVE_INFINITY,
    queryFn: () =>
      answer(() =>
        api.GET("/api/v1/runs/{run_id}/orders", {
          params: { path: { run_id: runId }, query: { type: ["limit", "stop"] } },
        }),
      ),
    enabled,
  });
}

/** The equity curve of the run (AC-8, AC-35). */
export function useEquity(runId: string, enabled: boolean) {
  return useQuery({
    queryKey: ["equity", runId],
    staleTime: Number.POSITIVE_INFINITY,
    queryFn: () => answer(() => api.GET("/api/v1/runs/{run_id}/equity", path(runId))),
    enabled,
  });
}

/** Fetched only once the run says it has chart data (plan 1.12). */
export function useTrades(runId: string, enabled: boolean) {
  return useQuery({
    queryKey: ["trades", runId],
    staleTime: Number.POSITIVE_INFINITY,
    queryFn: () => answer(() => api.GET("/api/v1/runs/{run_id}/trades", path(runId))),
    enabled,
  });
}

/** The chart of `[from, to)`; the previous answer stays in `data` while a new range loads
 * (AC-28, plan 1.7). */
/** One chart answer by range. Run files never change, so a held answer is never fetched again;
 * Retry's `refetch()` still asks again for a failed one (B6-one-paint Constraint 1.3,
 * B2-run-viewer AC-41). An answer with no observer is dropped after the default 5 minutes. */
export function useChartRange(runId: string, from: number | null, to: number | null, on = true) {
  return useQuery({
    staleTime: Number.POSITIVE_INFINITY,
    queryKey: ["chart", runId, from, to],
    queryFn: () =>
      answer(() =>
        api.GET("/api/v1/runs/{run_id}/chart", {
          params: {
            path: { run_id: runId },
            query: { from: from ?? undefined, to: to ?? undefined },
          },
        }),
      ),
    enabled: on && from !== null && to !== null,
    placeholderData: keepPreviousData,
  });
}

/** A table page or the viewer's strategy list never loads again on its own, not on focus or
 * reconnect (B3-live-view AC-8). */
const HELD_PAGE = { refetchOnWindowFocus: false, refetchOnReconnect: false } as const;

/** The strategy list. Each mount and window focus asks again, so run counts and tier badges follow
 * finished runs; `held` still asks on mount but not on focus or reconnect (the run viewer,
 * B3-live-view AC-8). */
export function useStrategies(held = false) {
  return useQuery({
    queryKey: ["strategies"],
    staleTime: 0,
    ...(held ? HELD_PAGE : {}),
    queryFn: () => answer(() => api.GET("/api/v1/strategies")),
  });
}

/** One page of the run list; `strategy` `-` is the empty name (plan 1.10). */
export function useRunList(
  type: string | undefined,
  strategy: string | undefined,
  offset: number,
  limit: number,
  running?: boolean,
) {
  return useQuery({
    queryKey: ["run-list", type ?? null, strategy ?? null, offset, limit, running ?? null],
    queryFn: () =>
      answer(() =>
        api.GET("/api/v1/runs", {
          params: { query: { type, strategy, offset, limit, running } },
        }),
      ),
    placeholderData: keepPreviousData,
  });
}

/** How often Live now asks again while its tab is shown (B3-live-view AC-22, plan 1.4 (b)). */
export const LIVE_NOW_MS = 3000;

/** The `running` runs of the page's type and strategy, oldest start first (AC-21). No stream: the
 * list is asked again every 3 s while the tab is visible. A run that leaves the list has ended, so
 * the run lists that leave out running runs load again and show it (AC-24). */
export function useLiveRuns(type: string | undefined, strategy: string | undefined) {
  const client = useQueryClient();
  const live = useQuery({
    queryKey: ["live-runs", type ?? null, strategy ?? null],
    queryFn: async () => {
      const list = await answer(() =>
        api.GET("/api/v1/runs", {
          params: { query: { type, strategy, status: "running", limit: 200 } },
        }),
      );
      return {
        ...list,
        runs: [...list.runs].sort((a, b) => a.created_utc.localeCompare(b.created_utc)),
      };
    },
    refetchInterval: () => (document.visibilityState === "hidden" ? false : LIVE_NOW_MS),
    refetchIntervalInBackground: false,
  });
  const shown = useRef<Set<string> | null>(null);
  useEffect(() => {
    if (!live.data) return;
    const now = new Set(live.data.runs.map((r) => r.run_id));
    const before = shown.current;
    shown.current = now;
    if (before && [...before].some((id) => !now.has(id))) {
      void client.invalidateQueries({ queryKey: ["run-list"] });
    }
  }, [client, live.data]);
  return live;
}

/** Whether this host may delete runs; a failed or non-2xx answer means it may not (AC-43). */
export function useAccess() {
  return useQuery({
    queryKey: ["access"],
    queryFn: async () => {
      try {
        const r = await api.GET("/api/v1/access");
        return r.response.ok && r.data?.writes === true;
      } catch {
        return false;
      }
    },
    retry: false,
    staleTime: Number.POSITIVE_INFINITY,
  });
}

export const LOG_PAGE = 50;

/** The first page shown newest first: `[name, runId, "desc", 0]`, the log's `[…, level, 0, "desc"]`. */
const isFirstNewest = (q: { queryKey: readonly unknown[] }) => {
  const k = q.queryKey;
  return k[0] === "log" ? k[3] === 0 && k[4] === "desc" : k[2] === "desc" && k[3] === 0;
};

/** A running run stored rows (B3-live-view AC-2, AC-3): the first page of each table shown newest
 * first loads again; every other page only turns stale, so it keeps its rows while it is on screen
 * and loads again when it is next opened. */
export function refreshTables(client: QueryClient, runId: string): void {
  for (const name of ["trades-page", "orders-page", "signals-page", "log"]) {
    void client.invalidateQueries({
      queryKey: [name, runId],
      predicate: (q) => !isFirstNewest(q),
      refetchType: "none",
    });
    void client.invalidateQueries({ queryKey: [name, runId], predicate: isFirstNewest });
  }
  // One answer, no pages: it loads again when the tab is open (B5-trade-breakdown AC-21).
  void client.invalidateQueries({ queryKey: ["breakdown", runId] });
}

/** The run's trades by entry hour, weekday, session and direction (B5-trade-breakdown AC-1). */
export function useBreakdown(runId: string, enabled = true) {
  return useQuery({
    queryKey: ["breakdown", runId],
    staleTime: Number.POSITIVE_INFINITY,
    ...HELD_PAGE,
    enabled,
    queryFn: () => answer(() => api.GET("/api/v1/runs/{run_id}/breakdown", path(runId))),
  });
}

/** One page of the log at `level` or above; its `counts` cover the whole log (AC-6, AC-16). */
export function useLogPage(
  runId: string,
  level: LogLevel,
  offset: number,
  sort: "asc" | "desc" = "asc",
) {
  return useQuery({
    queryKey: ["log", runId, level, offset, sort],
    staleTime: Number.POSITIVE_INFINITY,
    ...HELD_PAGE,
    queryFn: () =>
      answer(() =>
        api.GET("/api/v1/runs/{run_id}/log", {
          params: {
            path: { run_id: runId },
            query: { level, limit: LOG_PAGE, offset, ...(sort === "desc" ? { sort } : {}) },
          },
        }),
      ),
    placeholderData: keepPreviousData,
  });
}

export const TABLE_PAGE = 50;

/** A table's order: oldest first (file order) or newest first (B6-table-navigation AC-7, AC-8). */
export type Order = "asc" | "desc";

/** Keeps the previous page while the next loads, but never one of the other order (6.9, plan 1.5):
 * the key is `[name, runId, sort, offset]`. */
const sameSort =
  (sort: Order) =>
  <T>(previous: T | undefined, previousQuery?: { queryKey: readonly unknown[] }) =>
    previousQuery?.queryKey[2] === sort ? previous : undefined;

const otherOrder = (sort: Order): Order => (sort === "asc" ? "desc" : "asc");

/** One page of a table, held for the visit like chart answers: run files never change
 * (B6-one-paint 1.3, 7.1). */
const tradesPage = (runId: string, offset: number, sort: Order) =>
  queryOptions({
    queryKey: ["trades-page", runId, sort, offset],
    queryFn: () =>
      answer(() =>
        api.GET("/api/v1/runs/{run_id}/trades", {
          params: { path: { run_id: runId }, query: { limit: TABLE_PAGE, offset, sort } },
        }),
      ),
    staleTime: Number.POSITIVE_INFINITY,
    ...HELD_PAGE,
  });

const ordersPage = (runId: string, offset: number, sort: Order) =>
  queryOptions({
    queryKey: ["orders-page", runId, sort, offset],
    queryFn: () =>
      answer(() =>
        api.GET("/api/v1/runs/{run_id}/orders", {
          params: { path: { run_id: runId }, query: { limit: TABLE_PAGE, offset, sort } },
        }),
      ),
    staleTime: Number.POSITIVE_INFINITY,
    ...HELD_PAGE,
  });

const signalsPage = (runId: string, offset: number, sort: Order) =>
  queryOptions({
    queryKey: ["signals-page", runId, sort, offset],
    queryFn: () =>
      answer(() =>
        api.GET("/api/v1/runs/{run_id}/signals", {
          params: { path: { run_id: runId }, query: { limit: TABLE_PAGE, offset, sort } },
        }),
      ),
    staleTime: Number.POSITIVE_INFINITY,
    ...HELD_PAGE,
  });

/** Once a page of a table with rows arrives, loads that table's first page in the other order, once
 * per run (B6-one-paint AC-16, D-4); none for an empty table (6.10). A failed preload shows nothing:
 * the flip asks again (6.9). */
function usePreload(
  runId: string,
  total: number | undefined,
  prefetch: (client: QueryClient) => Promise<void>,
) {
  const client = useQueryClient();
  const done = useRef<string | null>(null);
  useEffect(() => {
    if (!total || done.current === runId) return;
    done.current = runId;
    void prefetch(client);
  }, [client, runId, total, prefetch]);
}

/** One page of trades (AC-21); `total` counts the whole run. */
export function useTradesPage(runId: string, offset: number, sort: Order = "asc") {
  const q = useQuery({ ...tradesPage(runId, offset, sort), placeholderData: sameSort(sort) });
  usePreload(runId, q.data?.total, (c) => c.prefetchQuery(tradesPage(runId, 0, otherOrder(sort))));
  return q;
}

/** One page of order events (AC-22). */
export function useOrdersPage(runId: string, offset: number, sort: Order = "asc") {
  const q = useQuery({ ...ordersPage(runId, offset, sort), placeholderData: sameSort(sort) });
  usePreload(runId, q.data?.total, (c) => c.prefetchQuery(ordersPage(runId, 0, otherOrder(sort))));
  return q;
}

/** One page of signals (AC-23). */
export function useSignalsPage(runId: string, offset: number, sort: Order = "asc") {
  const q = useQuery({ ...signalsPage(runId, offset, sort), placeholderData: sameSort(sort) });
  usePreload(runId, q.data?.total, (c) => c.prefetchQuery(signalsPage(runId, 0, otherOrder(sort))));
  return q;
}

/** Deletes a run; on 204 forgets its queries, refreshes the lists and opens the Runs page of its
 * strategy type (AC-45). A failure throws an `ApiError` for the dialog (AC-46). */
export function useDeleteRun() {
  const client = useQueryClient();
  const navigate = useNavigate();
  return useMutation({
    mutationFn: async ({ runId }: { runId: string; type: string }) => {
      const r = await api.DELETE("/api/v1/runs/{run_id}", path(runId)).catch(() => {
        throw new ApiError(null, null);
      });
      if (!r.response.ok) {
        const detail = (r.error as { detail?: unknown } | undefined)?.detail;
        throw new ApiError(r.response.status, typeof detail === "string" ? detail : null);
      }
    },
    onSuccess: (_, { runId, type }) => {
      navigate(`/strategies/${encodeURIComponent(type)}`);
      client.removeQueries({ predicate: (q) => q.queryKey[1] === runId });
      void client.invalidateQueries({ queryKey: ["run-list"] });
      void client.invalidateQueries({ queryKey: ["strategies"] });
    },
  });
}

/** Deletes a saved config and its runs; on 204 opens the type's defaults, drops the config's cached
 * copy and refreshes the tree and the Runs lists (B6-open-access AC-16, AC-18). A failure throws an `ApiError` for the dialog (AC-17). */
export function useDeleteConfig() {
  const client = useQueryClient();
  const navigate = useNavigate();
  return useMutation({
    mutationFn: async ({ type, name }: { type: string; name: string }) => {
      const r = await api
        .DELETE("/api/v1/strategies/{type}/{name}", { params: { path: { type, name } } })
        .catch(() => {
          throw new ApiError(null, null);
        });
      if (!r.response.ok) {
        const detail = (r.error as { detail?: unknown } | undefined)?.detail;
        throw new ApiError(r.response.status, typeof detail === "string" ? detail : null);
      }
    },
    onSuccess: (_, { type, name }) => {
      navigate(`/launch?type=${encodeURIComponent(type)}`);
      // A config saved again under this name must open with its own values, not these.
      client.removeQueries({ queryKey: ["strategy-config", type, name] });
      void client.invalidateQueries({ queryKey: ["strategies"] });
      void client.invalidateQueries({ queryKey: ["run-list"] });
    },
  });
}

// The Data page shows what it read when it opened: a new month version shows after a reload, not on
// window focus or reconnect (B2-data-view 6.8). Retry still refetches.
const STILL = Number.POSITIVE_INFINITY;

/** The profiles and one row per symbol of `profile`, or of the first profile (B2-data-view AC-1). */
export function usePrices(profile: string | undefined) {
  return useQuery({
    queryKey: ["data-prices", profile ?? null],
    staleTime: STILL,
    queryFn: () => answer(() => api.GET("/api/v1/data/prices", { params: { query: { profile } } })),
  });
}

/** One symbol's months (AC-19). */
export function useSymbolMonths(profile: string, symbol: string) {
  return useQuery({
    queryKey: ["data-months", profile, symbol],
    staleTime: STILL,
    queryFn: () =>
      answer(() =>
        api.GET("/api/v1/data/prices/{profile}/{symbol}", {
          params: { path: { profile, symbol } },
        }),
      ),
  });
}

/** One page of a symbol's gaps, longest first (AC-20). */
export function useSymbolGaps(profile: string, symbol: string, limit: number, offset: number) {
  return useQuery({
    queryKey: ["data-gaps", profile, symbol, limit, offset],
    staleTime: STILL,
    queryFn: () =>
      answer(() =>
        api.GET("/api/v1/data/prices/{profile}/{symbol}/gaps", {
          params: { path: { profile, symbol }, query: { limit, offset } },
        }),
      ),
    placeholderData: keepPreviousData,
  });
}

/** One page of a symbol's outlier bars, in time order (AC-20). */
export function useSymbolOutliers(profile: string, symbol: string, limit: number, offset: number) {
  return useQuery({
    queryKey: ["data-outliers", profile, symbol, limit, offset],
    staleTime: STILL,
    queryFn: () =>
      answer(() =>
        api.GET("/api/v1/data/prices/{profile}/{symbol}/outliers", {
          params: { path: { profile, symbol }, query: { limit, offset } },
        }),
      ),
    placeholderData: keepPreviousData,
  });
}

/** The stored reference datasets (AC-26). */
export function useDatasets() {
  return useQuery({
    queryKey: ["data-datasets"],
    staleTime: STILL,
    queryFn: () => answer(() => api.GET("/api/v1/data/datasets")),
  });
}

/** The versions of one dataset in one scope (AC-32). */
export function useDatasetVersions(name: string, scope: string, enabled = true) {
  return useQuery({
    queryKey: ["data-versions", name, scope],
    staleTime: STILL,
    queryFn: () =>
      answer(() =>
        api.GET("/api/v1/data/datasets/{name}/{scope}", { params: { path: { name, scope } } }),
      ),
    enabled,
  });
}

/** Every strategy type with its config schema (B4-launcher AC-2). */
export function useStrategyTypes() {
  return useQuery({
    queryKey: ["strategy-types"],
    staleTime: STILL,
    queryFn: () => answer(() => api.GET("/api/v1/strategy-types")),
  });
}

/** One config as stored, image or saved (B4-launcher AC-3, 6.1). */
export function useStrategyConfig(type: string, name: string, enabled = true) {
  return useQuery({
    queryKey: ["strategy-config", type, name],
    queryFn: () =>
      answer(() =>
        api.GET("/api/v1/strategies/{type}/{name}", { params: { path: { type, name } } }),
      ),
    enabled,
  });
}

const LIVE_JOB: readonly string[] = ["queued", "running"];

/** The run's drift check: its newest replay job and comparison, asked again every 2 s while that
 * job is queued or running (B3-drift-check AC-10). */
export function useDrift(runId: string, enabled = true) {
  return useQuery({
    queryKey: ["drift", runId],
    queryFn: () => answer(() => api.GET("/api/v1/runs/{run_id}/drift", path(runId))),
    enabled,
    refetchInterval: (q) => (LIVE_JOB.includes(q.state.data?.job?.status ?? "") ? 2000 : false),
  });
}

/** `POST /api/v1/runs/{run_id}/replay`: the replay job, new (201) or the one already active
 * (200); a refusal throws an `ApiError` with the `detail` (B3-drift-check AC-10, AC-15, AC-16).
 * `costs` is null for a signal run (AC-9, D-4). */
export function useStartReplay(runId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async (costs: Record<string, unknown> | null) =>
      (await sent(() =>
        api.POST("/api/v1/runs/{run_id}/replay", { ...path(runId), body: { costs } }),
      )) as Job,
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: ["drift", runId] });
      void client.invalidateQueries({ queryKey: ["jobs"] });
    },
  });
}

/** One job, asked again every second while it is queued or running (B4-launcher AC-39). */
export function useJob(jobId: string, enabled = true) {
  return useQuery({
    queryKey: ["job", jobId],
    queryFn: () =>
      answer(() => api.GET("/api/v1/jobs/{job_id}", { params: { path: { job_id: jobId } } })),
    enabled,
    refetchInterval: (q) => (LIVE_JOB.includes(q.state.data?.status ?? "") ? 1000 : false),
  });
}

/** The jobs in `status`, newest first, asked again every 5 s while mounted (B4-launcher AC-43). */
export function useJobs(status: JobStatus) {
  return useQuery({
    queryKey: ["jobs", status],
    queryFn: () =>
      answer(() => api.GET("/api/v1/jobs", { params: { query: { status, limit: 200 } } })),
    refetchInterval: 5000,
  });
}

/** The queued, running, failed and cancelled lists, each asked again every 5 s, so a job another
 * client sent that ended between two polls still shows (B4-launcher AC-43). When a job seen in
 * the queued or running list leaves them, the failed and cancelled lists are also asked again at
 * once, so the job shows in its new status even if those lists answered before it ended. */
export function useJobLists() {
  const client = useQueryClient();
  const queued = useJobs("queued");
  const running = useJobs("running");
  const failed = useJobs("failed");
  const cancelled = useJobs("cancelled");
  const live =
    queued.data && running.data
      ? [...queued.data.jobs, ...running.data.jobs].map((j) => j.job_id).join(" ")
      : null;
  const seen = useRef<string | null>(null);
  useEffect(() => {
    if (live === null) return;
    const now = new Set(live.split(" "));
    const before = seen.current === null ? [] : seen.current.split(" ").filter(Boolean);
    seen.current = live;
    if (before.some((id) => !now.has(id))) {
      void client.invalidateQueries({ queryKey: ["jobs", "failed"] });
      void client.invalidateQueries({ queryKey: ["jobs", "cancelled"] });
    }
  }, [live, client]);
  return [queued, running, failed, cancelled];
}

/** A write's answer: its body, or an `ApiError` with the answer's `detail`. */
async function sent<T>(request: () => Promise<Answer<T>>): Promise<T | undefined> {
  let r: Answer<T>;
  try {
    r = await request();
  } catch {
    throw new ApiError(null, null);
  }
  if (!r.response.ok) {
    const detail = (r.error as { detail?: unknown } | undefined)?.detail;
    throw new ApiError(r.response.status, typeof detail === "string" ? detail : null);
  }
  return r.data;
}

export type JobRequest = Partial<components["schemas"]["JobIn"]>;

/** Sends a job with its `Idempotency-Key` (B4-launcher AC-14); a refusal throws an `ApiError`
 * with the `detail` (AC-16). `seed` and `accept_short_history` go only when given. */
export function useSubmitJob() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async ({ body, key }: { body: JobRequest; key: string }) =>
      (await sent(() =>
        api.POST("/api/v1/jobs", {
          body: body as components["schemas"]["JobIn"],
          params: { header: { "idempotency-key": key } },
        }),
      )) as Job,
    onSuccess: (job) => {
      client.setQueryData(["job", job.job_id], job);
      void client.invalidateQueries({ queryKey: ["jobs"] });
    },
  });
}

/** The terminal's account, read once while `enabled` (Launch in Live or Signal) and never again
 * on focus, a segment switch or a timer (B3-live-launcher AC-12, 7.1); the cache entry goes with
 * the page, so the next Launch open reads again. */
export function useMt5Account(enabled: boolean) {
  return useQuery({
    queryKey: ["mt5-account"],
    enabled,
    retry: false,
    staleTime: Number.POSITIVE_INFINITY,
    gcTime: 0,
    refetchOnWindowFocus: false,
    refetchOnReconnect: false,
    queryFn: async () =>
      (await answer(() => api.GET("/api/v1/mt5/account"))) as unknown as MtAccount,
  });
}

/** `POST /api/v1/live-runs`: the answer, or an `ApiError` with the `detail` (AC-24). 120 s without
 * an answer counts as no answer (the API waits up to 30 s for the take and 60 s for the page). */
export function useStartLive() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async (body: components["schemas"]["LiveStartIn"]) =>
      (await sent(() =>
        api.POST("/api/v1/live-runs", { body, signal: AbortSignal.timeout(START_LIVE_MS) }),
      )) as components["schemas"]["LiveStartOut"],
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: ["live-runs"] });
      void client.invalidateQueries({ queryKey: ["run-list"] });
    },
  });
}

/** `POST /api/v1/runs/{run_id}/stop`: `stop(keepPositions)` throws an `ApiError`; 10 s without an
 * answer counts as no answer (AC-34). On 202 the run's `stop_requested` is set in the run and the
 * Live now caches at once (AC-33); on 409 the run and the lists are read again, so the page shows
 * the run's ended state (AC-35). */
export function useStopRun(runId: string) {
  const client = useQueryClient();
  const ended = () => {
    void client.invalidateQueries({ queryKey: ["run", runId] });
    void client.invalidateQueries({ queryKey: ["live-runs"] });
    void client.invalidateQueries({ queryKey: ["run-list"] });
  };
  const mutation = useMutation({
    mutationFn: async (keepPositions: boolean) =>
      (await sent(() =>
        api.POST("/api/v1/runs/{run_id}/stop", {
          ...path(runId),
          body: { keep_positions: keepPositions },
          signal: AbortSignal.timeout(STOP_RUN_MS),
        }),
      )) as StopAnswer,
    onSuccess: (out) => {
      client.setQueryData<Run>(["run", runId], (run) =>
        run ? { ...run, stop_requested: out.stop_requested } : run,
      );
      client.setQueriesData<{ runs: RunRow[] }>(
        { queryKey: ["live-runs"] },
        (list) =>
          list && {
            ...list,
            runs: list.runs.map((r) =>
              r.run_id === runId ? { ...r, stop_requested: out.stop_requested } : r,
            ),
          },
      );
    },
    onError: (error) => {
      if (error instanceof ApiError && error.status === 409) ended();
    },
  });
  return (keepPositions: boolean) => mutation.mutateAsync(keepPositions);
}

/** Cancels a queued or running job (B4-jobs AC-24, AC-25). */
export function useCancelJob() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async (jobId: string) =>
      (await sent(() =>
        api.POST("/api/v1/jobs/{job_id}/cancel", { params: { path: { job_id: jobId } } }),
      )) as Job,
    onSuccess: (job) => {
      client.setQueryData(["job", job.job_id], job);
      void client.invalidateQueries({ queryKey: ["jobs"] });
    },
  });
}

/** Removes a failed or cancelled job (B4-launcher AC-44, AC-45). */
export function useRemoveJob() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async (jobId: string) => {
      await sent(() =>
        api.DELETE("/api/v1/jobs/{job_id}", { params: { path: { job_id: jobId } } }),
      );
    },
    onSuccess: (_, jobId) => {
      client.removeQueries({ queryKey: ["job", jobId] });
      void client.invalidateQueries({ queryKey: ["jobs"] });
    },
  });
}

/** Saves a config as `strategies/<type>/<name>.json` (B4-launcher AC-28, AC-32, AC-33). With
 * `runId` the API renames that run to it, with `jobId` the job's run once it is done
 * (run-origin-2026-12-13 AC-14, AC-17); then the run, job, run lists and strategies are read again
 * so the viewer shows the new name and tier (AC-15). */
export function useSaveConfig() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async ({
      type,
      name,
      config,
      runId,
      jobId,
    }: {
      type: string;
      name: string;
      config: Record<string, unknown>;
      runId?: string;
      jobId?: string;
    }) =>
      (await sent(() =>
        api.POST("/api/v1/strategies/{type}/{name}", {
          params: {
            path: { type, name },
            query: { ...(runId ? { run_id: runId } : {}), ...(jobId ? { job_id: jobId } : {}) },
          },
          body: config,
        }),
      )) as components["schemas"]["SavedOut"],
    onSuccess: (_saved, { runId, jobId }) => {
      void client.invalidateQueries({ queryKey: ["strategies"] });
      if (runId) {
        void client.invalidateQueries({ queryKey: ["run", runId] });
        void client.invalidateQueries({ queryKey: ["run-list"] });
      }
      if (jobId) void client.invalidateQueries({ queryKey: ["job", jobId] });
    },
  });
}

/** Repeats only the given failed requests (B1-minimal-chart AC-31). */
export function retry(failed: UseQueryResult[]): void {
  for (const q of failed) void q.refetch();
}
