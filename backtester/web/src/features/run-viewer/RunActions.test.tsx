import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { createMemoryRouter, RouterProvider } from "react-router";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { I18nProvider } from "@/lib/i18n";
import { routes } from "@/routes";
import { RUN, RUN_ID, registerRunViewerHooks, TITLE } from "./runViewerHarness";

vi.mock("lightweight-charts", () => import("./chartRecorder").then((m) => m.chartLibrary()));
registerRunViewerHooks();

let writes: boolean;
let saved: { path: string; body: unknown }[];
let reads: string[];

// The harness answers the run's reads and says writes are not allowed; this answers the access
// probe and the save on top of it.
beforeEach(() => {
  writes = true;
  saved = [];
  reads = [];
  const inner = globalThis.fetch;
  vi.stubGlobal(
    "fetch",
    vi.fn(async (request: Request) => {
      const url = new URL(request.url);
      if (url.pathname === "/api/v1/access") return Response.json({ writes });
      if (request.method === "POST" && url.pathname.startsWith("/api/v1/strategies/")) {
        saved.push({ path: url.pathname + url.search, body: JSON.parse(await request.text()) });
        return Response.json({ config: "strategies/sample_ma_cross/mine.json" }, { status: 201 });
      }
      if (request.method === "GET") reads.push(url.pathname);
      return inner(request);
    }),
  );
});

function open(state?: unknown) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <I18nProvider>
      <QueryClientProvider client={client}>
        <RouterProvider
          router={createMemoryRouter(routes, {
            initialEntries: [{ pathname: `/runs/${RUN_ID}`, state }],
          })}
        />
      </QueryClientProvider>
    </I18nProvider>,
  );
}

// AC-20, AC-29, AC-46
describe("Rerun and Save as config…", () => {
  it("Rerun opens Launch filled from this run", async () => {
    open();
    const rerun = await screen.findByRole("link", { name: "Rerun" });
    expect(rerun).toHaveAttribute("href", `/launch?rerun=${RUN_ID}`);
  });

  it("Save as config… stores the run's config and period", async () => {
    open();
    await userEvent.click(await screen.findByRole("button", { name: "Save as config…" }));
    const dialog = await screen.findByRole("dialog");
    await userEvent.type(within(dialog).getByRole("textbox", { name: "Name" }), "mine");
    await userEvent.click(within(dialog).getByRole("button", { name: "Save" }));
    expect(
      await within(dialog).findByText("strategies/sample_ma_cross/mine.json"),
    ).toBeInTheDocument();
    expect(saved).toEqual([
      {
        path: `/api/v1/strategies/sample_ma_cross/mine?run_id=${RUN_ID}`,
        body: { ...RUN.record.config, period: { from: "2025-03-01", to: "2025-06-30" } },
      },
    ]);
  });

  // run-origin-2026-12-13 AC-15, AC-21
  it("says the run moves, and reads the run and the strategies again after the save", async () => {
    open();
    await userEvent.click(await screen.findByRole("button", { name: "Save as config…" }));
    const dialog = await screen.findByRole("dialog");
    await userEvent.type(within(dialog).getByRole("textbox", { name: "Name" }), "mine");
    const line = within(dialog).getByText(/^This run moves to the new config/);
    expect(line.textContent).toBe(
      "This run moves to the new config: Runs lists and counts it under mine, no longer under eurusd_h1.",
    );
    const reread = (path: string) => reads.filter((r) => r === path).length;
    const run = reread(`/api/v1/runs/${RUN_ID}`);
    const strategies = reread("/api/v1/strategies");
    await userEvent.click(within(dialog).getByRole("button", { name: "Save" }));
    await within(dialog).findByText("strategies/sample_ma_cross/mine.json");
    await waitFor(() => {
      expect(reread(`/api/v1/runs/${RUN_ID}`)).toBe(run + 1);
      expect(reread("/api/v1/strategies")).toBe(strategies + 1);
    });
  });

  it("are hidden where writes are not allowed", async () => {
    writes = false;
    open();
    expect(await screen.findByRole("heading", { name: TITLE })).toBeInTheDocument();
    // The access answer has come: Delete… waits for the same one.
    await new Promise((r) => setTimeout(r, 50));
    expect(screen.queryByRole("link", { name: "Rerun" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Save as config…" })).toBeNull();
  });
});

// AC-27, AC-39
describe("reused note", () => {
  const NOTE =
    "Same inputs as the run of 2026-12-07 05:00 -05:00; opened it instead of running again.";

  it("shows when the job page opened the run with reused on, until dismissed", async () => {
    open({ reused: true });
    expect(await screen.findByText(NOTE)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Dismiss" }));
    expect(screen.queryByText(NOTE)).toBeNull();
  });

  it("is not there for a run opened from a link or with reused off", async () => {
    open({ reused: false });
    expect(await screen.findByRole("heading", { name: TITLE })).toBeInTheDocument();
    expect(screen.queryByText(NOTE)).toBeNull();
  });
});
