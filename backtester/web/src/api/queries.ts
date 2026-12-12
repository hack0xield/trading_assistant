import {
  keepPreviousData,
  type UseQueryResult,
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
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
    queryFn: () => answer(() => api.GET("/api/v1/runs/{run_id}", path(runId))),
    enabled,
  });
}

/** Limit and stop orders as columns (AC-7, AC-32); they may fail without taking the chart down. */
export function useOrders(runId: string, enabled: boolean) {
  return useQuery({
    queryKey: ["orders", runId],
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
    queryFn: () => answer(() => api.GET("/api/v1/runs/{run_id}/equity", path(runId))),
    enabled,
  });
}

/** Fetched only once the run says it has chart data (plan 1.12). */
export function useTrades(runId: string, enabled: boolean) {
  return useQuery({
    queryKey: ["trades", runId],
    queryFn: () => answer(() => api.GET("/api/v1/runs/{run_id}/trades", path(runId))),
    enabled,
  });
}

/** The chart of `[from, to)`; the previous answer stays in `data` while a new range loads
 * (AC-28, plan 1.7). */
export function useChartRange(runId: string, from: number | null, to: number | null, on = true) {
  return useQuery({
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

export function useStrategies() {
  return useQuery({
    queryKey: ["strategies"],
    queryFn: () => answer(() => api.GET("/api/v1/strategies")),
  });
}

/** One page of the run list; `strategy` `-` is the empty name (plan 1.10). */
export function useRunList(
  type: string | undefined,
  strategy: string | undefined,
  offset: number,
  limit: number,
) {
  return useQuery({
    queryKey: ["run-list", type ?? null, strategy ?? null, offset, limit],
    queryFn: () =>
      answer(() =>
        api.GET("/api/v1/runs", { params: { query: { type, strategy, offset, limit } } }),
      ),
    placeholderData: keepPreviousData,
  });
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

/** One page of the log at `level` or above; its `counts` cover the whole log (AC-6, AC-16). */
export function useLogPage(runId: string, level: LogLevel, offset: number) {
  return useQuery({
    queryKey: ["log", runId, level, offset],
    queryFn: () =>
      answer(() =>
        api.GET("/api/v1/runs/{run_id}/log", {
          params: { path: { run_id: runId }, query: { level, limit: LOG_PAGE, offset } },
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

/** One page of trades (AC-21); `total` counts the whole run. */
export function useTradesPage(runId: string, offset: number, sort: Order = "asc") {
  return useQuery({
    queryKey: ["trades-page", runId, sort, offset],
    queryFn: () =>
      answer(() =>
        api.GET("/api/v1/runs/{run_id}/trades", {
          params: { path: { run_id: runId }, query: { limit: TABLE_PAGE, offset, sort } },
        }),
      ),
    placeholderData: sameSort(sort),
  });
}

/** One page of order events (AC-22). */
export function useOrdersPage(runId: string, offset: number, sort: Order = "asc") {
  return useQuery({
    queryKey: ["orders-page", runId, sort, offset],
    queryFn: () =>
      answer(() =>
        api.GET("/api/v1/runs/{run_id}/orders", {
          params: { path: { run_id: runId }, query: { limit: TABLE_PAGE, offset, sort } },
        }),
      ),
    placeholderData: sameSort(sort),
  });
}

/** One page of signals (AC-23). */
export function useSignalsPage(runId: string, offset: number, sort: Order = "asc") {
  return useQuery({
    queryKey: ["signals-page", runId, sort, offset],
    queryFn: () =>
      answer(() =>
        api.GET("/api/v1/runs/{run_id}/signals", {
          params: { path: { run_id: runId }, query: { limit: TABLE_PAGE, offset, sort } },
        }),
      ),
    placeholderData: sameSort(sort),
  });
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

/** Repeats only the given failed requests (B1-minimal-chart AC-31). */
export function retry(failed: UseQueryResult[]): void {
  for (const q of failed) void q.refetch();
}
