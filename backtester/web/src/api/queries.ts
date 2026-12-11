import { keepPreviousData, type UseQueryResult, useQuery } from "@tanstack/react-query";
import { api } from "./client";
import type { components } from "./schema";

export type Run = components["schemas"]["RunOut"];
export type Trade = components["schemas"]["TradeOut"];
export type Strategies = components["schemas"]["StrategiesOut"];
export type RunRow = components["schemas"]["RunRowOut"];
export type Chart = components["schemas"]["ChartOut"];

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

/** Repeats only the given failed requests (B1-minimal-chart AC-31). */
export function retry(failed: UseQueryResult[]): void {
  for (const q of failed) void q.refetch();
}
