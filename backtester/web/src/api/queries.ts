import { type UseQueryResult, useQuery } from "@tanstack/react-query";
import { api } from "./client";
import type { components } from "./schema";

export type Run = components["schemas"]["RunOut"];
export type Trade = components["schemas"]["TradeOut"];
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

export function useRun(runId: string) {
  return useQuery({
    queryKey: ["run", runId],
    queryFn: () => answer(() => api.GET("/api/v1/runs/{run_id}", path(runId))),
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

export function useChart(runId: string, enabled: boolean) {
  return useQuery({
    queryKey: ["chart", runId],
    queryFn: () => answer(() => api.GET("/api/v1/runs/{run_id}/chart", path(runId))),
    enabled,
  });
}

/** Repeats only the given failed requests (B1-minimal-chart AC-31). */
export function retry(failed: UseQueryResult[]): void {
  for (const q of failed) void q.refetch();
}
