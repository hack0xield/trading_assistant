import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { createMemoryRouter, RouterProvider } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import { I18nProvider, LANG_KEY } from "@/lib/i18n";
import { routes } from "@/routes";

const SCHEMA = {
  type: "object",
  properties: {
    type: { const: "demo", type: "string" },
    instruments: { items: { type: "string" }, maxItems: 1, minItems: 1, type: "array" },
    params: { type: "object", properties: {}, additionalProperties: true },
  },
  required: ["type", "instruments", "params"],
};
const CONFIG = {
  type: "demo",
  instruments: ["EURUSD"],
  params: {},
  period: { from: "2020-10-01", to: "2026-09-30" },
};
const entry = (name: string, saved: boolean | null, runs = 1) => ({
  name,
  config: saved === null ? null : `strategies/demo/${name}.json`,
  runs,
  tier: "rare",
  saved,
});
const strategies = () => ({
  types: [
    {
      type: "demo",
      version: 2,
      runs: 3,
      strategies: [entry("mine", true), entry("repo", false), entry("gone", null)],
    },
  ],
});

type Reply = Response | ((url: URL) => Response);
type Sent = { method: string; path: string; search: string };
const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });

function serve(replies: Record<string, Reply> = {}) {
  const sent: Sent[] = [];
  const table: Record<string, Reply> = {
    "GET /api/v1/access": json({ writes: true }),
    "GET /api/v1/strategies": () => json(strategies()),
    "GET /api/v1/strategy-types": json({
      types: [{ type: "demo", version: 2, description: "Demo", config_schema: SCHEMA }],
    }),
    "GET /api/v1/strategies/demo/mine": json(CONFIG),
    "GET /api/v1/strategies/demo/repo": json(CONFIG),
    "GET /api/v1/strategies/demo/gone": json(CONFIG),
    "GET /api/v1/data/prices": json({
      profiles: [],
      profile: null,
      profile_file: true,
      calendar: null,
      symbols: [],
      server_time: null,
    }),
    "GET /api/v1/data/datasets": json({ datasets: [] }),
    "GET /api/v1/runs": json({ total: 2, runs: [] }),
    ...replies,
  };
  vi.stubGlobal(
    "fetch",
    vi.fn(async (request: Request) => {
      const url = new URL(request.url);
      sent.push({ method: request.method, path: url.pathname, search: url.search });
      const reply = table[`${request.method} ${url.pathname}`] ?? json({ detail: "no stub" }, 404);
      return (typeof reply === "function" ? reply(url) : reply).clone();
    }),
  );
  return sent;
}

function open(path: string) {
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

const trigger = () => screen.findByRole("button", { name: "Delete…" });

afterEach(() => {
  vi.unstubAllGlobals();
  localStorage.clear();
});

describe("Delete config button (AC-14)", () => {
  it("shows for a saved config", async () => {
    serve();
    open("/launch?config=demo/mine");
    expect(await trigger()).toBeInTheDocument();
  });

  it.each([
    ["a repo config", "/launch?config=demo/repo"],
    ["a name with saved null", "/launch?config=demo/gone"],
    ["the type's defaults", "/launch?type=demo"],
  ])("is absent for %s", async (_, path) => {
    serve();
    open(path);
    await screen.findByRole("button", { name: "Save as config…" });
    await waitFor(() => expect(screen.queryByRole("button", { name: "Delete…" })).toBeNull());
  });

  it("is absent for a rerun and a job of a defaults entry", async () => {
    serve({
      "GET /api/v1/jobs/J1": json({
        job_id: "J1",
        status: "failed",
        strategy: "demo",
        config: {},
        overrides: {},
        rerun_of: null,
        from: "2022-01-03",
        to: "2022-03-31",
        error_code: "run_error",
        error: "x",
      }),
    });
    open("/launch?job=J1");
    await screen.findByRole("button", { name: "Save as config…" });
    expect(screen.queryByRole("button", { name: "Delete…" })).toBeNull();
  });
});

describe("Delete config dialog", () => {
  it("counts the runs of the name, not the tier count (AC-15)", async () => {
    const sent = serve();
    open("/launch?config=demo/mine");
    await userEvent.click(await trigger());
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText("Delete config demo/mine?")).toBeInTheDocument();
    expect(dialog).toHaveTextContent("strategies/demo/mine.json");
    expect(await within(dialog).findByText(/Deletes 2 runs/)).toBeInTheDocument();
    const asked = sent.filter((s) => s.path === "/api/v1/runs");
    expect(
      asked.some((s) => s.search.includes("strategy=mine") && s.search.includes("type=demo")),
    ).toBe(true);
    expect(within(dialog).getByRole("button", { name: "Cancel" })).toBeInTheDocument();
    expect(within(dialog).getByRole("button", { name: "Delete config" })).toBeInTheDocument();
  });

  it("says there are no runs for 0", async () => {
    serve({ "GET /api/v1/runs": json({ total: 0, runs: [] }) });
    open("/launch?config=demo/mine");
    await userEvent.click(await trigger());
    expect(await screen.findByText("No runs are stored under this name.")).toBeInTheDocument();
  });

  it("on 204 opens the type's defaults and reads the tree again (AC-16)", async () => {
    const sent = serve({
      "DELETE /api/v1/strategies/demo/mine": new Response(null, { status: 204 }),
    });
    const router = open("/launch?config=demo/mine");
    await userEvent.click(await trigger());
    const before = sent.filter((s) => s.path === "/api/v1/strategies").length;
    await userEvent.click(await screen.findByRole("button", { name: "Delete config" }));
    await waitFor(() => expect(router.state.location.search).toBe("?type=demo"));
    expect(router.state.location.pathname).toBe("/launch");
    await waitFor(() =>
      expect(sent.filter((s) => s.path === "/api/v1/strategies").length).toBeGreaterThan(before),
    );
    expect(sent.some((s) => s.method === "DELETE")).toBe(true);
  });

  it("opens a config saved again under the deleted name with its new values (AC-18)", async () => {
    let stored = CONFIG;
    const sent = serve({
      "DELETE /api/v1/strategies/demo/mine": new Response(null, { status: 204 }),
      "GET /api/v1/strategies/demo/mine": () => json(stored),
      "POST /api/v1/strategies/demo/mine": () => {
        stored = { ...CONFIG, period: { from: "2021-01-04", to: "2022-06-30" } };
        return json({ config: "strategies/demo/mine.json" }, 201);
      },
    });
    const router = open("/launch?config=demo/mine");
    const from = () => screen.findByRole("textbox", { name: "period.from" });
    expect(await from()).toHaveValue("2020-10-01");
    await userEvent.click(await trigger());
    await userEvent.click(await screen.findByRole("button", { name: "Delete config" }));
    await waitFor(() => expect(router.state.location.search).toBe("?type=demo"));
    await userEvent.click(await screen.findByRole("button", { name: "Save as config…" }));
    await userEvent.type(await screen.findByRole("textbox", { name: "Name" }), "mine");
    await userEvent.click(screen.getByRole("button", { name: "Save" }));
    await screen.findByRole("status");
    expect(sent.some((s) => s.method === "POST")).toBe(true);
    await userEvent.keyboard("{Escape}");
    await router.navigate("/launch?config=demo/mine");
    await waitFor(async () => expect(await from()).toHaveValue("2021-01-04"));
  });

  it("keeps the dialog open with the reason and status on 500 (AC-17)", async () => {
    serve({ "DELETE /api/v1/strategies/demo/mine": json({ detail: "disk full" }, 500) });
    const router = open("/launch?config=demo/mine");
    await userEvent.click(await trigger());
    await userEvent.click(await screen.findByRole("button", { name: "Delete config" }));
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("disk full · HTTP 500");
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    expect(router.state.location.search).toBe("?config=demo/mine");
  });

  it("speaks Russian (AC-21)", async () => {
    localStorage.setItem(LANG_KEY, "ru");
    serve();
    open("/launch?config=demo/mine");
    await userEvent.click(await screen.findByRole("button", { name: "Удалить…" }));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText("Удалить конфиг demo/mine?")).toBeInTheDocument();
    expect(await within(dialog).findByText(/запуски под этим именем: 2/)).toBeInTheDocument();
    expect(within(dialog).getByRole("button", { name: "Отмена" })).toBeInTheDocument();
    expect(within(dialog).getByRole("button", { name: "Удалить конфиг" })).toBeInTheDocument();
  });
});
