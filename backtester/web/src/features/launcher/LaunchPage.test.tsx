import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { createMemoryRouter, RouterProvider } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { I18nProvider } from "@/lib/i18n";
import { routes } from "@/routes";

const RUN = "01JFZ8M3QK7T2V9C4XWB6N5RDA";
const JOB = "01JFZ8M3QK7T2V9C4XWB6N5JOB";

const SCHEMA = {
  $defs: {
    Params: {
      additionalProperties: false,
      properties: {
        take_profit: {
          default: "mz0",
          description: "Take profit at the near or far boundary",
          enum: ["mz0", "mz100"],
          type: "string",
          "x-category": "Exit",
        },
        zigzag_depth: {
          default: 12,
          description: "ZigZag depth",
          maximum: 100,
          minimum: 2,
          type: "integer",
          "x-category": "Entry",
        },
      },
      type: "object",
    },
    Risk: {
      oneOf: [
        {
          additionalProperties: false,
          properties: {
            mode: { const: "fixed", default: "fixed", description: "How volume is set" },
            volume: { default: 1.0, description: "Lots", exclusiveMinimum: 0, type: "number" },
          },
          type: "object",
        },
        {
          additionalProperties: false,
          properties: {
            mode: { const: "percent", description: "How volume is set" },
            percent: { description: "Percent", exclusiveMinimum: 0, maximum: 10, type: "number" },
          },
          required: ["mode", "percent"],
          type: "object",
        },
      ],
    },
  },
  properties: {
    type: { const: "demo", type: "string" },
    instruments: { items: { type: "string" }, maxItems: 1, minItems: 1, type: "array" },
    params: { $ref: "#/$defs/Params" },
    risk: { $ref: "#/$defs/Risk" },
    period: { type: "object" },
    datasets: { items: { type: "string" }, type: "array" },
  },
  required: ["type", "instruments", "params"],
  type: "object",
};

const CONFIG = {
  type: "demo",
  instruments: ["EURUSD"],
  risk: { volume: 1.0 },
  params: { take_profit: "mz100" },
  datasets: ["cme_margins"],
  period: { from: "2020-10-01", to: "2026-09-30" },
};

const STRATEGIES = {
  types: [
    {
      type: "demo",
      version: 2,
      runs: 9,
      strategies: [
        { name: "eurusd_c", config: "strategies/demo/eurusd_c.json", runs: 4, tier: "rare" },
        { name: "gbpusd_a", config: "strategies/demo/gbpusd_a.json", runs: 0, tier: "untested" },
        { name: "old_one", config: null, runs: 5, tier: "rare" },
      ],
    },
    { type: "other", version: 1, runs: 0, strategies: [] },
  ],
};

const record = (over: Record<string, unknown> = {}) => ({
  record: {
    run_id: RUN,
    strategy: { type: "demo", version: 2, name: "eurusd_c" },
    config: { ...CONFIG, period: undefined, risk: { mode: "fixed", volume: 1 } },
    period: { from: "2021-01-04", to: "2021-06-30" },
    seed: 7,
    datasets: [{ name: "cme_margins", profile: "global", version: 3 }],
    ...over,
  },
});

const job = (over: Record<string, unknown> = {}) => ({
  job_id: JOB,
  status: "failed",
  strategy: "demo/eurusd_c",
  config: {},
  overrides: { params: { zigzag_depth: 30 } },
  rerun_of: null,
  from: "2022-01-03",
  to: "2022-03-31",
  error_code: "run_error",
  error: "x",
  ...over,
});

type Reply = Response | "throw" | ((body: unknown) => Response | "throw");
type Sent = { method: string; path: string; body: unknown; key: string | null };

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });

/** Answers the Launch page's reads; `replies` overrides a `METHOD /path`. */
function serve(replies: Record<string, Reply | Reply[]> = {}) {
  const sent: Sent[] = [];
  const routes: Record<string, Reply | Reply[]> = {
    "GET /api/v1/access": json({ writes: true }),
    "GET /api/v1/strategies": json(STRATEGIES),
    "GET /api/v1/strategy-types": json({
      types: [{ type: "demo", version: 2, description: "Demo", config_schema: SCHEMA }],
    }),
    "GET /api/v1/strategies/demo/eurusd_c": json(CONFIG),
    "GET /api/v1/data/prices": json({
      profiles: ["metaquotes-demo"],
      profile: "metaquotes-demo",
      profile_file: true,
      calendar: null,
      symbols: [{ symbol: "EURUSD" }, { symbol: "GBPUSD" }],
      server_time: { zone: "Europe/Athens", shift_hours: 0 },
    }),
    "GET /api/v1/data/datasets": json({
      datasets: [
        {
          name: "cme_margins",
          kind: "effective-dated",
          scope: "global",
          description: "CME maintenance margins",
          latest: 4,
        },
      ],
    }),
    "GET /api/v1/data/datasets/cme_margins/global": json({
      versions: [{ version: 4 }, { version: 3 }],
    }),
    [`GET /api/v1/runs/${RUN}`]: json(record()),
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
        path: url.pathname,
        body,
        key: request.headers.get("idempotency-key"),
      });
      let reply = routes[name] ?? json({ detail: `no stub for ${name}` }, 404);
      if (Array.isArray(reply)) reply = reply.shift() ?? json({}, 500);
      if (typeof reply === "function") reply = reply(body);
      if (reply === "throw") throw new TypeError("network");
      return reply.clone();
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

const posts = (sent: Sent[], path = "/api/v1/jobs") =>
  sent.filter((s) => s.method === "POST" && s.path === path);
const row = (key: string) => document.querySelector(`[data-key="${key}"]`) as HTMLElement;
const runButton = () => screen.getByRole("button", { name: /^(Run backtest|Rerun)$/ });
const form = () => screen.findByRole("textbox", { name: "params.zigzag_depth" });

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
  it("shows one line and no Launch link where writes are not allowed", async () => {
    serve({ "GET /api/v1/access": json({ writes: false }) });
    open("/launch");
    expect(
      await screen.findByText("Launch works only through the SSH tunnel."),
    ).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Launch" })).toBeNull();
    expect(screen.queryByRole("navigation", { name: "Start from" })).toBeNull();
  });

  it("shows Launch in the top bar where writes are allowed", async () => {
    serve();
    open("/launch");
    expect(await screen.findByRole("link", { name: "Launch" })).toHaveAttribute("href", "/launch");
  });
});

// AC-1
describe("tree", () => {
  it("lists each type's defaults and its configs with tiers, filtered by text", async () => {
    serve();
    open("/launch");
    const tree = await screen.findByRole("navigation", { name: "Start from" });
    await within(tree).findByText("eurusd_c");
    expect(within(tree).getByRole("link", { name: /^demo/ })).toHaveAttribute(
      "href",
      "/launch?type=demo",
    );
    expect(within(tree).getByRole("link", { name: /eurusd_c/ })).toHaveAttribute(
      "href",
      "/launch?config=demo/eurusd_c",
    );
    expect(within(tree).getByRole("link", { name: /eurusd_c/ })).toHaveTextContent("rare · 4");
    expect(within(tree).getByRole("link", { name: /gbpusd_a/ })).toHaveTextContent("untested");
    expect(within(tree).queryByText("old_one")).toBeNull(); // no file
    await userEvent.type(screen.getByRole("searchbox", { name: "Filter strategies" }), "gbp");
    expect(within(tree).queryByText("eurusd_c")).toBeNull();
    expect(within(tree).getByText("gbpusd_a")).toBeInTheDocument();
    expect(within(tree).queryByText("other")).toBeNull();
  });
});

// AC-2, AC-4, AC-8, AC-9, AC-13, AC-15
describe("a type's defaults", () => {
  it("shows the groups and defaults, checks the period and sends the whole config", async () => {
    const sent = serve({ "POST /api/v1/jobs": json({ ...job(), status: "queued" }, 201) });
    const router = open("/launch?type=demo");
    await form();
    const headings = screen.getAllByRole("heading", { level: 2 }).map((h) => h.textContent);
    expect(headings.slice(1, 7)).toEqual([
      "Instrument and period3 fields",
      "Risk2 fields",
      "Datasets0 fields · versions from Data",
      "Exit1 fields · params of demo",
      "Entry1 fields · params of demo",
      "Backtest",
    ]);
    expect(row("params.zigzag_depth")).toHaveTextContent("Default 12 · 2 to 100");
    expect(row("params.take_profit")).toHaveTextContent("Default mz0 · mz0, mz100");
    expect(row("instruments")).toHaveTextContent("No default");
    expect(runButton()).toBeDisabled();
    expect(row("instruments")).toHaveTextContent("Required: the schema gives no default");

    await screen.findByRole("option", { name: "GBPUSD" });
    await userEvent.selectOptions(screen.getByRole("combobox", { name: "instruments" }), "GBPUSD");
    await userEvent.type(screen.getByRole("textbox", { name: "period.from" }), "2020-10-01");
    expect(row("period.from")).toHaveTextContent(
      "Starts 2020-10-01 00:00 server (UTC+03:00) = 2020-10-01 00:00 Europe/Kyiv (UTC+03:00)",
    );
    await userEvent.type(screen.getByRole("textbox", { name: "period.to" }), "2020-09-30");
    expect(row("period.to")).toHaveTextContent("Before period.from");
    expect(runButton()).toBeDisabled();
    await userEvent.clear(screen.getByRole("textbox", { name: "period.to" }));
    await userEvent.type(screen.getByRole("textbox", { name: "period.to" }), "2021-03-31");
    expect(row("period.to")).toHaveTextContent(
      "Ends 2021-04-01 00:00 server (UTC+03:00) = 2021-04-01 00:00 Europe/Kyiv (UTC+03:00)",
    );
    await userEvent.click(runButton());
    await waitFor(() => expect(router.state.location.pathname).toBe(`/jobs/${JOB}`));
    expect(posts(sent)[0]?.body).toEqual({
      config: {
        type: "demo",
        instruments: ["GBPUSD"],
        risk: { mode: "fixed", volume: 1 },
        params: { take_profit: "mz0", zigzag_depth: 12 },
        period: { from: "2020-10-01", to: "2021-03-31" },
      },
      from: "2020-10-01",
      to: "2021-03-31",
    });
  });
});

// AC-5
describe("a number-or-constant field", () => {
  it("offers each constant and a number, with the input and unit only for the number", async () => {
    const costs = {
      additionalProperties: false,
      properties: {
        spread_points: {
          anyOf: [
            { minimum: 0, type: "integer" },
            { const: "bar", type: "string" },
          ],
          description: "Spread",
        },
      },
      required: ["spread_points"],
      type: "object",
    };
    const schema = {
      ...SCHEMA,
      $defs: { ...SCHEMA.$defs, Costs: costs },
      properties: { ...SCHEMA.properties, costs: { $ref: "#/$defs/Costs" } },
    };
    serve({
      "GET /api/v1/strategy-types": json({
        types: [{ type: "demo", version: 2, description: "Demo", config_schema: schema }],
      }),
      "GET /api/v1/strategies/demo/eurusd_c": json({ ...CONFIG, costs: { spread_points: "bar" } }),
    });
    open("/launch?config=demo/eurusd_c");
    await form();
    const choice = within(row("costs.spread_points"));
    const modes = choice.getByRole("group", { name: "costs.spread_points: number or constant" });
    const bar = within(modes).getByRole("button", { name: "bar" });
    const number = within(modes).getByRole("button", { name: "Number" });
    expect(bar).toHaveAttribute("aria-pressed", "true");
    expect(number).toHaveAttribute("aria-pressed", "false");
    expect(choice.queryByRole("textbox", { name: "costs.spread_points" })).toBeNull();
    expect(choice.queryByText("pts")).toBeNull();

    await userEvent.click(number);
    expect(number).toHaveAttribute("aria-pressed", "true");
    const input = choice.getByRole("textbox", { name: "costs.spread_points" });
    expect(choice.getByText("pts")).toBeInTheDocument();
    await userEvent.type(input, "7");
    expect(input).toHaveValue("7");
    expect(row("costs.spread_points")).toHaveTextContent("edited");

    await userEvent.click(bar);
    expect(choice.queryByRole("textbox", { name: "costs.spread_points" })).toBeNull();
    expect(choice.queryByText("pts")).toBeNull();
  });
});

// AC-3, AC-7, AC-10–AC-12, AC-14, AC-16, 6.7
describe("a config", () => {
  it("sends its name with the edits as overrides, one key per set of values", async () => {
    const sent = serve({
      "POST /api/v1/jobs": [
        json({ detail: "queue full (20 jobs)" }, 429),
        "throw",
        json({ ...job(), status: "queued" }, 201),
      ],
    });
    const router = open("/launch?config=demo/eurusd_c");
    const depth = await form();
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(
      "New backtest demo / eurusd_c",
    );
    expect(
      within(row("params.take_profit")).getByRole("button", { name: "mz100" }),
    ).toHaveAttribute("aria-pressed", "true");
    await userEvent.clear(depth);
    await userEvent.type(depth, "20");
    expect(row("params.zigzag_depth")).toHaveTextContent("edited");
    expect(
      within(row("params.zigzag_depth")).getByRole("button", { name: "Reset to 12" }),
    ).toBeInTheDocument();
    const select = screen.getByRole("combobox", { name: "cme_margins" });
    await within(select).findByRole("option", { name: "Pinned to v3" });
    expect(
      within(select)
        .getAllByRole("option")
        .map((o) => o.textContent),
    ).toEqual(["Latest when the run starts (v4)", "Pinned to v4", "Pinned to v3"]);
    await userEvent.selectOptions(select, "cme_margins@3");
    expect(document.body).toHaveTextContent("demo v2 / eurusd_c");
    expect(document.body).toHaveTextContent("2 fields · from eurusd_c");

    await userEvent.click(runButton());
    expect(await screen.findByRole("alert")).toHaveTextContent("queue full (20 jobs) (HTTP 429)");
    expect(depth).toHaveValue("20");
    await userEvent.click(runButton()); // the answer is lost
    expect(await screen.findByRole("alert")).toHaveTextContent("No answer from the API");
    await userEvent.click(runButton());
    await waitFor(() => expect(router.state.location.pathname).toBe(`/jobs/${JOB}`));
    const [a, b, c] = posts(sent);
    expect(a?.body).toEqual({
      strategy: "demo/eurusd_c",
      from: "2020-10-01",
      to: "2026-09-30",
      overrides: { params: { zigzag_depth: 20 }, datasets: ["cme_margins@3"] },
    });
    expect(a?.key).toBeTruthy();
    expect([b?.key, c?.key]).toEqual([a?.key, a?.key]);
  });

  it("takes a new key when the values change and shows a 422 detail", async () => {
    const sent = serve({ "POST /api/v1/jobs": json({ detail: "overrides: params.x: bad" }, 422) });
    const router = open("/launch?config=demo/eurusd_c");
    await form();
    await userEvent.click(runButton());
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "overrides: params.x: bad (HTTP 422)",
    );
    await userEvent.click(within(row("params.take_profit")).getByRole("button", { name: "mz0" }));
    await userEvent.click(runButton());
    await waitFor(() => expect(posts(sent)).toHaveLength(2));
    const [a, b] = posts(sent);
    expect(a?.body).toEqual({ strategy: "demo/eurusd_c", from: "2020-10-01", to: "2026-09-30" });
    expect(b?.key).not.toBe(a?.key);
    expect(router.state.location.pathname).toBe("/launch");
  });

  it("6.1: shows the API's detail and no form for a file it cannot read", async () => {
    serve({
      "GET /api/v1/strategies/demo/eurusd_c": json(
        { detail: "strategies/demo/eurusd_c.json: not a readable JSON file" },
        404,
      ),
    });
    open("/launch?config=demo/eurusd_c");
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "strategies/demo/eurusd_c.json: not a readable JSON file (HTTP 404)",
    );
    expect(screen.queryByRole("textbox", { name: "params.zigzag_depth" })).toBeNull();
  });
});

// AC-20, AC-21, AC-26, 6.2
describe("rerun", () => {
  it("starts from the run with its datasets pinned and sends rerun_of with the edits", async () => {
    const sent = serve({ "POST /api/v1/jobs": json({ ...job(), status: "queued" }, 201) });
    open(`/launch?rerun=${RUN}`);
    await form();
    expect(screen.getByText(RUN, { selector: "a" })).toHaveAttribute("href", `/runs/${RUN}`);
    expect(document.body).toHaveTextContent("same config, seed 7 and data versions as that run.");
    expect(screen.getByRole("textbox", { name: "period.from" })).toHaveValue("2021-01-04");
    expect(screen.getByRole("combobox", { name: "cme_margins" })).toHaveValue("cme_margins@3");
    const volume = screen.getByRole("textbox", { name: "risk.volume" });
    await userEvent.clear(volume);
    await userEvent.type(volume, "2");
    await userEvent.click(runButton());
    await waitFor(() => expect(posts(sent)).toHaveLength(1));
    expect(posts(sent)[0]?.body).toEqual({
      rerun_of: RUN,
      from: "2021-01-04",
      to: "2021-06-30",
      overrides: { risk: { volume: 2 } },
    });
  });

  it("lists keys the schema no longer has and sends a removed one as null (AC-26, AC-21)", async () => {
    const config = { ...CONFIG, period: undefined, params: { take_profit: "mz0", old_key: 3 } };
    const sent = serve({
      [`GET /api/v1/runs/${RUN}`]: json(record({ config })),
      "POST /api/v1/jobs": json({ ...job(), status: "queued" }, 201),
    });
    open(`/launch?rerun=${RUN}`);
    await form();
    expect(document.body).toHaveTextContent("params.old_key = 3");
    expect(runButton()).toBeDisabled();
    await userEvent.click(screen.getByRole("button", { name: "Remove params.old_key" }));
    expect(runButton()).toBeEnabled();
    await userEvent.click(runButton());
    await waitFor(() => expect(posts(sent)).toHaveLength(1));
    expect(posts(sent)[0]?.body).toEqual({
      rerun_of: RUN,
      from: "2021-01-04",
      to: "2021-06-30",
      overrides: { params: { old_key: null } },
    });
  });

  it("6.2: names a strategy type that no longer exists and shows no form", async () => {
    serve({
      [`GET /api/v1/runs/${RUN}`]: json(
        record({ strategy: { type: "gone", version: 1, name: "x" } }),
      ),
    });
    open(`/launch?rerun=${RUN}`);
    expect(await screen.findByRole("alert")).toHaveTextContent("unknown strategy type gone");
    expect(screen.queryByRole("button", { name: "Rerun" })).toBeNull();
  });
});

// AC-41
describe("a job", () => {
  it("opens with the job's period and its overrides edited, from its config", async () => {
    serve({ [`GET /api/v1/jobs/${JOB}`]: json(job()) });
    open(`/launch?job=${JOB}`);
    expect(await form()).toHaveValue("30");
    expect(row("params.zigzag_depth")).toHaveTextContent("edited");
    expect(screen.getByRole("textbox", { name: "period.from" })).toHaveValue("2022-01-03");
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("demo / eurusd_c");
  });
});

// AC-28, AC-32, AC-33
describe("Save as config…", () => {
  it("shows the file, sends the form's values and shows the API's refusal", async () => {
    const sent = serve({
      "POST /api/v1/strategies/demo/eurusd_c_tp0": json(
        { detail: "config demo/eurusd_c_tp0 exists" },
        409,
      ),
      "POST /api/v1/strategies/demo/eurusd_c_tp1": json(
        { config: "strategies/demo/eurusd_c_tp1.json" },
        201,
      ),
    });
    open("/launch?config=demo/eurusd_c");
    await form();
    await userEvent.click(screen.getByRole("button", { name: "Save as config…" }));
    const dialog = await screen.findByRole("dialog");
    await userEvent.type(within(dialog).getByRole("textbox", { name: "Name" }), "eurusd_c_tp0");
    expect(dialog).toHaveTextContent("File strategies/demo/eurusd_c_tp0.json");
    await userEvent.click(within(dialog).getByRole("button", { name: "Save" }));
    expect(await within(dialog).findByRole("alert")).toHaveTextContent(
      "config demo/eurusd_c_tp0 exists (HTTP 409)",
    );
    const name = within(dialog).getByRole("textbox", { name: "Name" });
    await userEvent.clear(name);
    await userEvent.type(name, "eurusd_c_tp1");
    await userEvent.click(within(dialog).getByRole("button", { name: "Save" }));
    expect(await within(dialog).findByRole("status")).toHaveTextContent(
      "Saved as strategies/demo/eurusd_c_tp1.json",
    );
    expect(posts(sent, "/api/v1/strategies/demo/eurusd_c_tp1")[0]?.body).toEqual({
      type: "demo",
      instruments: ["EURUSD"],
      risk: { mode: "fixed", volume: 1 },
      params: { take_profit: "mz100", zigzag_depth: 12 },
      datasets: ["cme_margins"],
      period: { from: "2020-10-01", to: "2026-09-30" },
    });
  });
});
