import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { createMemoryRouter, RouterProvider } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Job } from "@/api/queries";
import { I18nProvider } from "@/lib/i18n";
import { routes } from "@/routes";

const JOB = "01JFZ8M3QK7T2V9C4XWB6N5JOB";
const RUN = "01JFZ8M3QK7T2V9C4XWB6N5RDA";

const CONFIG = {
  type: "demo",
  instruments: ["EURUSD"],
  timeframes: ["M1", "H4"],
  params: { take_profit: "mz100" },
  datasets: ["cme_margins", "trading_calendar@7"],
};

const job = (over: Partial<Job> = {}): Job => ({
  job_id: JOB,
  status: "queued",
  strategy: "demo/eurusd_c",
  config: CONFIG,
  overrides: { params: { take_profit: "mz100" } },
  rerun_of: null,
  from: "2020-10-01",
  to: "2026-09-30",
  seed: 0,
  accept_short_history: false,
  requester: "admin",
  created_utc: "2026-12-11T12:05:02Z",
  started_utc: null,
  finished_utc: null,
  progress: null,
  run_id: null,
  link: null,
  reused: false,
  error_code: null,
  error: null,
  available_from: null,
  ...over,
});

type Reply = Response | "throw" | ((body: unknown) => Response);
type Sent = { method: string; path: string; body: unknown; key: string | null };

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });

/** Answers `METHOD /path`; a list answers in turn and repeats its last reply. */
function serve(replies: Record<string, Reply | Reply[]>) {
  const sent: Sent[] = [];
  const all: Record<string, Reply | Reply[]> = {
    "GET /api/v1/access": json({ writes: true }),
    "GET /api/v1/jobs": json({ jobs: [], total: 0 }),
    ...replies,
  };
  vi.stubGlobal(
    "fetch",
    vi.fn(async (request: Request) => {
      const url = new URL(request.url);
      const name = `${request.method} ${url.pathname}`;
      const text = request.method === "GET" ? "" : await request.text();
      const body = text ? JSON.parse(text) : null;
      sent.push({
        method: request.method,
        path: `${url.pathname}${url.search}`,
        body,
        key: request.headers.get("idempotency-key"),
      });
      let reply = all[name] ?? json({ detail: `no stub for ${name}` }, 404);
      if (Array.isArray(reply)) reply = (reply.length > 1 ? reply.shift() : reply[0]) as Reply;
      if (typeof reply === "function") reply = reply(body);
      if (reply === "throw") throw new TypeError("network");
      return reply.clone();
    }),
  );
  return sent;
}

function open(path = `/jobs/${JOB}`) {
  const router = createMemoryRouter(routes, { initialEntries: [path] });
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

const status = () => screen.findByTestId("job-status");

beforeEach(() => {
  vi.spyOn(Intl.DateTimeFormat.prototype, "resolvedOptions").mockReturnValue({
    ...new Intl.DateTimeFormat().resolvedOptions(),
    timeZone: "Europe/Kyiv",
  });
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

// AC-46
describe("access", () => {
  it("shows one line and asks for no job where writes are not allowed", async () => {
    const sent = serve({ "GET /api/v1/access": json({ writes: false }) });
    open();
    expect(
      await screen.findByText("Job pages work only through the SSH tunnel."),
    ).toBeInTheDocument();
    expect(sent.some((s) => s.path.startsWith("/api/v1/jobs"))).toBe(false);
  });
});

// AC-37
describe("a queued or running job", () => {
  it("shows its place in line, what was requested, when it was queued, and Cancel…", async () => {
    const sent = serve({
      [`GET /api/v1/jobs/${JOB}`]: json(job()),
      "GET /api/v1/jobs": json({
        jobs: [
          job({ job_id: "LATER", created_utc: "2026-12-11T12:05:02.500Z" }),
          job(),
          job({ job_id: "OLDER", created_utc: "2026-12-11T12:04:00Z" }),
        ],
        total: 3,
      }),
    });
    open();
    await waitFor(async () => expect(await status()).toHaveTextContent("◌ Queued · 1 in line"));
    expect(sent.find((s) => s.path.startsWith("/api/v1/jobs?"))?.path).toContain("status=queued");
    const requested = screen.getByRole("heading", { name: "What was requested" }).parentElement;
    const card = within(requested as HTMLElement);
    expect(card.getByText("demo/eurusd_c")).toBeInTheDocument();
    expect(card.getByText("params.take_profit")).toBeInTheDocument();
    expect(card.getByText("EURUSD · M1, H4")).toBeInTheDocument();
    expect(card.getByText("2020-10-01 – 2026-09-30")).toBeInTheDocument();
    expect(card.getByText("cme_margins, trading_calendar@7")).toBeInTheDocument();
    const timing = within(
      screen.getByRole("heading", { name: "Timing" }).parentElement as HTMLElement,
    );
    expect(timing.getByText("2026-12-11 14:05 +02:00")).toBeInTheDocument();
    expect(timing.getByText("not yet")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Cancel…" })).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Edit and run again" })).toBeNull();
  });

  // AC-38
  it("shows a running job's percentage and progress line", async () => {
    serve({
      [`GET /api/v1/jobs/${JOB}`]: json(
        job({
          status: "running",
          started_utc: "2026-12-11T12:05:05Z",
          progress: "processed 2023-06",
        }),
      ),
    });
    open();
    await waitFor(async () => expect(await status()).toHaveTextContent("◌ Running · 46%"));
    expect(screen.getByText("33 of 72 months simulated")).toBeInTheDocument();
    expect(screen.getByRole("progressbar")).toHaveAttribute("aria-valuenow", "46");
    expect(screen.getByText("processed 2023-06")).toBeInTheDocument();
  });

  // AC-40
  it("cancels after the confirmation and shows the job cancelled", async () => {
    const sent = serve({
      [`GET /api/v1/jobs/${JOB}`]: json(job({ status: "running" })),
      [`POST /api/v1/jobs/${JOB}/cancel`]: json(
        job({ status: "cancelled", error_code: "cancelled", error: "cancelled by admin" }),
      ),
    });
    open();
    await userEvent.click(await screen.findByRole("button", { name: "Cancel…" }));
    const dialog = await screen.findByRole("dialog");
    expect(sent.some((s) => s.method === "POST")).toBe(false);
    await userEvent.click(within(dialog).getByRole("button", { name: "Cancel job" }));
    await waitFor(async () => expect(await status()).toHaveTextContent("■ Cancelled"));
    expect(sent.filter((s) => s.method === "POST").map((s) => s.path)).toEqual([
      `/api/v1/jobs/${JOB}/cancel`,
    ]);
    expect(screen.getByRole("link", { name: "Edit and run again" })).toBeInTheDocument();
  });

  it("keeps a refused cancel in the dialog with its reason", async () => {
    serve({
      [`GET /api/v1/jobs/${JOB}`]: json(job({ status: "running" })),
      [`POST /api/v1/jobs/${JOB}/cancel`]: json({ detail: `job ${JOB} is done` }, 409),
    });
    open();
    await userEvent.click(await screen.findByRole("button", { name: "Cancel…" }));
    const dialog = await screen.findByRole("dialog");
    await userEvent.click(within(dialog).getByRole("button", { name: "Cancel job" }));
    expect(await within(dialog).findByRole("alert")).toHaveTextContent(
      `job ${JOB} is done (HTTP 409)`,
    );
  });
});

// AC-39
describe("a job that becomes done", () => {
  it("turns into its run's viewer with no reload, passing reused on", async () => {
    serve({
      [`GET /api/v1/jobs/${JOB}`]: [
        json(job({ status: "running" })),
        json(job({ status: "done", run_id: RUN, reused: true })),
      ],
    });
    const router = open();
    await waitFor(() => expect(router.state.location.pathname).toBe(`/runs/${RUN}`), {
      timeout: 3000,
    });
    expect(router.state.location.state).toEqual({ reused: true });
    // Replaced, so Back does not land on the job page again.
    expect(router.state.historyAction).toBe("REPLACE");
  });
});

// AC-41, AC-42, AC-29, 9.4
describe("a failed job", () => {
  const failed = (over: Partial<Job> = {}) =>
    job({
      status: "failed",
      started_utc: "2026-12-11T12:05:05Z",
      finished_utc: "2026-12-11T12:06:00Z",
      error_code: "short_history",
      error: "EURUSD history starts 2021-01-04\u001b[0m",
      available_from: "2021-01-04",
      ...over,
    });

  it("shows its error code and escaped error, and Edit and run again opens Launch", async () => {
    serve({ [`GET /api/v1/jobs/${JOB}`]: json(failed()) });
    const router = open();
    await waitFor(async () => expect(await status()).toHaveTextContent("✕ Failed"));
    expect(screen.getByText("short_history")).toBeInTheDocument();
    expect(screen.getByText("EURUSD history starts 2021-01-04\\u001b[0m")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Cancel…" })).toBeNull();
    await userEvent.click(screen.getByRole("link", { name: "Edit and run again" }));
    expect(router.state.location.pathname).toBe("/launch");
    expect(router.state.location.search).toBe(`?job=${JOB}`);
  });

  it("Run from <day> sends the same request with accept_short_history and opens the new job", async () => {
    const sent = serve({
      [`GET /api/v1/jobs/${JOB}`]: json(failed()),
      "POST /api/v1/jobs": json(job({ job_id: "NEXT" }), 201),
    });
    const router = open();
    expect(await screen.findByText("The history starts on 2021-01-04.")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Run from 2021-01-04" }));
    await waitFor(() => expect(router.state.location.pathname).toBe("/jobs/NEXT"));
    const post = sent.find((s) => s.method === "POST" && s.path === "/api/v1/jobs");
    expect(post?.body).toEqual({
      strategy: "demo/eurusd_c",
      overrides: { params: { take_profit: "mz100" } },
      from: "2020-10-01",
      to: "2026-09-30",
      seed: 0,
      accept_short_history: true,
    });
    expect(post?.key).toBeTruthy();
  });

  it("shows no Run from for other error codes", async () => {
    serve({
      [`GET /api/v1/jobs/${JOB}`]: json(
        failed({ error_code: "run_error", error: "boom", available_from: null }),
      ),
    });
    open();
    expect(await screen.findByText("boom")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^Run from/ })).toBeNull();
  });

  it("Save as config… stores the job's config and period", async () => {
    const sent = serve({
      [`GET /api/v1/jobs/${JOB}`]: json(failed()),
      "POST /api/v1/strategies/demo/mine": json({ config: "strategies/demo/mine.json" }, 201),
    });
    open();
    await userEvent.click(await screen.findByRole("button", { name: "Save as config…" }));
    const dialog = await screen.findByRole("dialog");
    await userEvent.type(within(dialog).getByRole("textbox", { name: "Name" }), "mine");
    await userEvent.click(within(dialog).getByRole("button", { name: "Save" }));
    expect(await within(dialog).findByText("strategies/demo/mine.json")).toBeInTheDocument();
    const post = sent.find((s) => s.path === "/api/v1/strategies/demo/mine");
    expect(post?.body).toEqual({ ...CONFIG, period: { from: "2020-10-01", to: "2026-09-30" } });
  });

  // run-origin-2026-12-13 AC-17, AC-18, AC-21
  it("Save as config… on a queued job says its run moves and sends the job; on a failed job it does not", async () => {
    const save = {
      "POST /api/v1/strategies/demo/mine": json({ config: "strategies/demo/mine.json" }, 201),
    };
    const sent = serve({ [`GET /api/v1/jobs/${JOB}`]: json(job()), ...save });
    open();
    await userEvent.click(await screen.findByRole("button", { name: "Save as config…" }));
    const dialog = await screen.findByRole("dialog");
    await userEvent.type(within(dialog).getByRole("textbox", { name: "Name" }), "mine");
    expect(within(dialog).getByText(/^When this job finishes, its run moves/).textContent).toBe(
      "When this job finishes, its run moves to the new config: Runs lists and counts it under mine, no longer under eurusd_c.",
    );
    await userEvent.click(within(dialog).getByRole("button", { name: "Save" }));
    await within(dialog).findByText("strategies/demo/mine.json");
    expect(sent.some((s) => s.path === `/api/v1/strategies/demo/mine?job_id=${JOB}`)).toBe(true);
  });

  it("Save as config… on a failed job names no run", async () => {
    const sent = serve({
      [`GET /api/v1/jobs/${JOB}`]: json(failed()),
      "POST /api/v1/strategies/demo/mine": json({ config: "strategies/demo/mine.json" }, 201),
    });
    open();
    await userEvent.click(await screen.findByRole("button", { name: "Save as config…" }));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).queryByText(/moves to the new config/)).toBeNull();
    await userEvent.type(within(dialog).getByRole("textbox", { name: "Name" }), "mine");
    await userEvent.click(within(dialog).getByRole("button", { name: "Save" }));
    await within(dialog).findByText("strategies/demo/mine.json");
    expect(sent.find((s) => s.method === "POST")?.path).toBe("/api/v1/strategies/demo/mine");
  });

  // AC-44
  it("Remove… deletes the job after the confirmation and opens Runs", async () => {
    const sent = serve({
      [`GET /api/v1/jobs/${JOB}`]: json(failed({ status: "cancelled" })),
      [`DELETE /api/v1/jobs/${JOB}`]: new Response(null, { status: 204 }),
    });
    const router = open();
    await userEvent.click(await screen.findByRole("button", { name: "Remove…" }));
    const dialog = await screen.findByRole("dialog");
    await userEvent.click(within(dialog).getByRole("button", { name: "Remove job" }));
    await waitFor(() => expect(router.state.location.pathname).toBe("/strategies"));
    expect(sent.filter((s) => s.method === "DELETE").map((s) => s.path)).toEqual([
      `/api/v1/jobs/${JOB}`,
    ]);
  });
});

// 6.8
describe("a removed job", () => {
  it("says there is no such job and links back to Runs", async () => {
    serve({ [`GET /api/v1/jobs/${JOB}`]: json({ detail: `no job ${JOB}` }, 404) });
    const router = open();
    expect(await screen.findByText(`no job ${JOB}`)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("link", { name: "Back to Runs" }));
    expect(router.state.location.pathname).toBe("/strategies");
  });
});
