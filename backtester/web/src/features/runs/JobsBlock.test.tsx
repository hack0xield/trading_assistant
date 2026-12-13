import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { createMemoryRouter, RouterProvider } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Job } from "@/api/queries";
import { I18nProvider } from "@/lib/i18n";
import { routes } from "@/routes";

const job = (id: string, status: string, created: string, over: Partial<Job> = {}): Job => ({
  job_id: id,
  status,
  strategy: "demo/eurusd_c",
  config: { type: "demo" },
  overrides: null,
  rerun_of: null,
  from: "2020-10-01",
  to: "2026-09-30",
  seed: 0,
  accept_short_history: false,
  requester: "admin",
  created_utc: created,
  started_utc: null,
  finished_utc: null,
  progress: null,
  run_id: null,
  link: null,
  reused: false,
  error_code: status === "failed" ? "run_error" : null,
  error: status === "failed" ? "bridge did not answer" : null,
  available_from: null,
  ...over,
});

type Lists = Record<string, Job[]>;
type Sent = { method: string; path: string };

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });

/** Answers the Runs page; `lists` holds the jobs per status and follows a removal. */
function serve(lists: Lists, writes = true) {
  const sent: Sent[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (request: Request) => {
      const url = new URL(request.url);
      sent.push({ method: request.method, path: `${url.pathname}${url.search}` });
      const p = url.pathname;
      if (p === "/api/v1/access") return json({ writes });
      if (p === "/api/v1/strategies") return json({ types: [] });
      if (p === "/api/v1/runs") return json({ runs: [], total: 0 });
      if (p === "/api/v1/jobs") {
        const jobs = lists[url.searchParams.get("status") ?? ""] ?? [];
        return json({ jobs, total: jobs.length });
      }
      const id = p.split("/")[4] ?? "";
      if (request.method === "DELETE") {
        for (const k of Object.keys(lists))
          lists[k] = (lists[k] ?? []).filter((j) => j.job_id !== id);
        return new Response(null, { status: 204 });
      }
      if (request.method === "POST" && p.endsWith("/cancel")) {
        const found = (lists.running ?? []).find((j) => j.job_id === id) as Job;
        return json({ ...found, status: "cancelled" });
      }
      return json({ detail: "no stub" }, 404);
    }),
  );
  return sent;
}

function open() {
  const router = createMemoryRouter(routes, { initialEntries: ["/strategies"] });
  render(
    <I18nProvider>
      <QueryClientProvider
        client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
      >
        <RouterProvider router={router} />
      </QueryClientProvider>
    </I18nProvider>,
  );
  return router;
}

const LISTS = (): Lists => ({
  queued: [job("Q1", "queued", "2026-12-11T12:00:00Z")],
  running: [job("R1", "running", "2026-12-11T11:00:00Z", { progress: "processed 2023-06" })],
  failed: [job("F1", "failed", "2026-12-11T12:00:00.500Z", { strategy: "demo" })],
  cancelled: [job("C1", "cancelled", "2026-12-10T09:00:00Z")],
});

beforeEach(() => {
  vi.spyOn(Intl.DateTimeFormat.prototype, "resolvedOptions").mockReturnValue({
    ...new Intl.DateTimeFormat().resolvedOptions(),
    timeZone: "Europe/Kyiv",
  });
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

const block = async () =>
  within((await screen.findByRole("heading", { name: /^Jobs/ })).parentElement as HTMLElement);

// AC-43
describe("Jobs block", () => {
  it("lists queued, running, failed and cancelled jobs newest first above History", async () => {
    const sent = serve(LISTS());
    open();
    const jobs = await block();
    const rows = jobs.getAllByRole("row").slice(1);
    expect(rows.map((r) => r.getAttribute("aria-label"))).toEqual(["F1", "Q1", "R1", "C1"]);
    expect(within(rows[0] as HTMLElement).getByText("✕ Failed")).toBeInTheDocument();
    expect(within(rows[0] as HTMLElement).getByText("bridge did not answer")).toBeInTheDocument();
    expect(within(rows[0] as HTMLElement).getByText("demo")).toBeInTheDocument();
    expect(within(rows[1] as HTMLElement).getByText("◌ Queued")).toBeInTheDocument();
    expect(within(rows[2] as HTMLElement).getByText("◌ Running")).toBeInTheDocument();
    expect(within(rows[3] as HTMLElement).getByText("■ Cancelled")).toBeInTheDocument();
    expect(within(rows[3] as HTMLElement).getByText("2020-10-01 – 2026-09-30")).toBeInTheDocument();
    expect(within(rows[3] as HTMLElement).getByText("2026-12-10 11:00 +02:00")).toBeInTheDocument();
    const statuses = sent
      .filter((s) => s.path.startsWith("/api/v1/jobs?"))
      .map((s) => new URLSearchParams(s.path.split("?")[1]).get("status"));
    expect(new Set(statuses)).toEqual(new Set(["queued", "running", "failed", "cancelled"]));
    // Above History.
    const history = screen.getByRole("heading", { name: /^History/ });
    const heading = screen.getByRole("heading", { name: /^Jobs/ });
    expect(
      heading.compareDocumentPosition(history) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
  });

  it("opens a job's page from its row", async () => {
    serve(LISTS());
    const router = open();
    const jobs = await block();
    await userEvent.click(jobs.getByText("bridge did not answer"));
    expect(router.state.location.pathname).toBe("/jobs/F1");
  });

  // 6.15
  it("is not there when no job is queued, running, failed or cancelled", async () => {
    const sent = serve({});
    open();
    await screen.findByRole("heading", { name: /^History/ });
    await waitFor(() =>
      expect(sent.filter((s) => s.path.startsWith("/api/v1/jobs?")).length).toBe(4),
    );
    expect(screen.queryByRole("heading", { name: /^Jobs/ })).toBeNull();
  });

  // AC-43 (code review N1): a job that ends shows in its new status within the 5 s poll.
  it("shows a running job that failed and a queued one cancelled in their new status", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const lists = LISTS();
    serve(lists);
    open();
    const jobs = await block();
    expect(within(jobs.getByRole("row", { name: "R1" })).getByText("◌ Running")).toBeVisible();
    const [ran, waited] = [lists.running?.[0] as Job, lists.queued?.[0] as Job];
    lists.running = [];
    lists.queued = [];
    lists.failed = [
      { ...ran, status: "failed", error_code: "run_error", error: "run stopped" },
      ...(lists.failed ?? []),
    ];
    lists.cancelled = [{ ...waited, status: "cancelled" }, ...(lists.cancelled ?? [])];
    await vi.advanceTimersByTimeAsync(5000);
    await waitFor(() =>
      expect(within(screen.getByRole("row", { name: "R1" })).getByText("✕ Failed")).toBeVisible(),
    );
    expect(within(screen.getByRole("row", { name: "R1" })).getByText("run stopped")).toBeVisible();
    expect(within(screen.getByRole("row", { name: "Q1" })).getByText("■ Cancelled")).toBeVisible();
  });

  // AC-43 (code review N3): a job sent elsewhere that ended before a live poll saw it still shows.
  it("shows a job another client sent that failed or was cancelled between two polls", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const lists = LISTS();
    serve(lists);
    open();
    const jobs = await block();
    expect(jobs.getAllByRole("row")).toHaveLength(5);
    lists.failed = [
      job("F2", "failed", "2026-12-11T13:00:00Z", { error: "no bars" }),
      ...(lists.failed ?? []),
    ];
    lists.cancelled = [job("C2", "cancelled", "2026-12-11T13:00:00Z"), ...(lists.cancelled ?? [])];
    await vi.advanceTimersByTimeAsync(5000);
    await waitFor(() =>
      expect(within(screen.getByRole("row", { name: "F2" })).getByText("✕ Failed")).toBeVisible(),
    );
    expect(within(screen.getByRole("row", { name: "F2" })).getByText("no bars")).toBeVisible();
    expect(within(screen.getByRole("row", { name: "C2" })).getByText("■ Cancelled")).toBeVisible();
  });

  // AC-46
  it("is hidden and asks for no jobs where writes are not allowed", async () => {
    const sent = serve(LISTS(), false);
    open();
    await screen.findByRole("heading", { name: /^History/ });
    await waitFor(() => expect(sent.some((s) => s.path === "/api/v1/access")).toBe(true));
    expect(screen.queryByRole("heading", { name: /^Jobs/ })).toBeNull();
    expect(sent.some((s) => s.path.startsWith("/api/v1/jobs"))).toBe(false);
  });

  // AC-44
  it("Remove… deletes a failed job after the confirmation and it leaves the block", async () => {
    const sent = serve(LISTS());
    const router = open();
    const jobs = await block();
    const row = jobs.getAllByRole("row").find((r) => r.getAttribute("aria-label") === "F1");
    await userEvent.click(within(row as HTMLElement).getByRole("button", { name: "Remove…" }));
    const dialog = await screen.findByRole("dialog");
    expect(sent.some((s) => s.method === "DELETE")).toBe(false);
    await userEvent.click(within(dialog).getByRole("button", { name: "Remove job" }));
    await waitFor(() => expect(screen.queryByRole("row", { name: "F1" })).toBeNull());
    expect(sent.filter((s) => s.method === "DELETE").map((s) => s.path)).toEqual([
      "/api/v1/jobs/F1",
    ]);
    expect(router.state.location.pathname).toBe("/strategies");
  });

  // AC-40
  it("Cancel… cancels a running job after the confirmation", async () => {
    const sent = serve(LISTS());
    open();
    const jobs = await block();
    const row = jobs.getAllByRole("row").find((r) => r.getAttribute("aria-label") === "R1");
    await userEvent.click(within(row as HTMLElement).getByRole("button", { name: "Cancel…" }));
    const dialog = await screen.findByRole("dialog");
    await userEvent.click(within(dialog).getByRole("button", { name: "Cancel job" }));
    await waitFor(() =>
      expect(sent.filter((s) => s.method === "POST").map((s) => s.path)).toEqual([
        "/api/v1/jobs/R1/cancel",
      ]),
    );
  });
});
