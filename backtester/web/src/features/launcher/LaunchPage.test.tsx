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
        {
          name: "eurusd_c",
          config: "strategies/demo/eurusd_c.json",
          runs: 4,
          tier: "rare",
          saved: false,
        },
        {
          name: "gbpusd_a",
          config: "strategies/demo/gbpusd_a.json",
          runs: 0,
          tier: "untested",
          saved: false,
        },
        { name: "old_one", config: null, runs: 5, tier: "rare", saved: null },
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
    expect(row("params.zigzag_depth")).toHaveTextContent("demo default: 12 · 2 to 100");
    expect(row("params.take_profit")).toHaveTextContent("demo default: mz0 · mz0, mz100");
    expect(row("instruments")).toHaveTextContent("demo default: none");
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
      within(row("params.zigzag_depth")).getByRole("button", { name: "Undo edit: back to 12" }),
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

// B3-live-launcher D-9: a live run's record holds no Costs; its rerun form shows the bar Costs.
describe("rerun of a live run", () => {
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
      min_spread_points: { default: 0, description: "Floor", minimum: 0, type: "integer" },
      commission_per_lot: { default: 0, description: "Commission", minimum: 0, type: "number" },
      slippage_points: { default: 0, description: "Slippage", minimum: 0, type: "integer" },
    },
    required: ["spread_points"],
    type: "object",
  };
  const schema = {
    ...SCHEMA,
    $defs: { ...SCHEMA.$defs, Costs: costs },
    properties: { ...SCHEMA.properties, costs: { $ref: "#/$defs/Costs" } },
    required: [...SCHEMA.required, "costs"],
  };
  const COST_KEYS = [
    "costs.spread_points",
    "costs.min_spread_points",
    "costs.commission_per_lot",
    "costs.slippage_points",
  ];
  const serveRun = (over: Record<string, unknown>) =>
    serve({
      "GET /api/v1/strategy-types": json({
        types: [{ type: "demo", version: 2, description: "Demo", config_schema: schema }],
      }),
      [`GET /api/v1/runs/${RUN}`]: json(record(over)),
      "POST /api/v1/jobs": json({ ...job(), status: "queued" }, 201),
    });
  const spreadMode = (name: string) =>
    within(row("costs.spread_points")).getByRole("button", { name });

  it("AC-54 shows the bar Costs as the run's values, none edited and no problem", async () => {
    serveRun({ mode: "live" });
    open(`/launch?rerun=${RUN}`);
    await form();
    expect(spreadMode("bar")).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByRole("textbox", { name: "costs.min_spread_points" })).toHaveValue("0");
    expect(screen.getByRole("textbox", { name: "costs.commission_per_lot" })).toHaveValue("0");
    expect(screen.getByRole("textbox", { name: "costs.slippage_points" })).toHaveValue("0");
    for (const key of COST_KEYS) expect(row(key)).not.toHaveTextContent("edited");
    expect(screen.queryByText(/to fix before Run/)).toBeNull();
    expect(runButton()).toBeEnabled();
  });

  it("AC-55 sends no costs override when no Costs field was edited", async () => {
    const sent = serveRun({ mode: "live" });
    open(`/launch?rerun=${RUN}`);
    await form();
    await userEvent.click(runButton());
    await waitFor(() => expect(posts(sent)).toHaveLength(1));
    expect(posts(sent)[0]?.body).toEqual({ rerun_of: RUN, from: "2021-01-04", to: "2021-06-30" });
  });

  it("AC-55 sends only the edited Costs field over the bar Costs", async () => {
    const sent = serveRun({ mode: "live" });
    open(`/launch?rerun=${RUN}`);
    await form();
    const commission = screen.getByRole("textbox", { name: "costs.commission_per_lot" });
    await userEvent.clear(commission);
    await userEvent.type(commission, "3.5");
    expect(row("costs.commission_per_lot")).toHaveTextContent("edited");
    await userEvent.click(runButton());
    await waitFor(() => expect(posts(sent)).toHaveLength(1));
    expect(posts(sent)[0]?.body).toEqual({
      rerun_of: RUN,
      from: "2021-01-04",
      to: "2021-06-30",
      overrides: { costs: { commission_per_lot: 3.5 } },
    });
  });

  it("AC-57 keeps the Costs of a run whose record holds them", async () => {
    const own = { spread_points: 7, min_spread_points: 0, commission_per_lot: 3.5 };
    const config = { ...CONFIG, period: undefined, costs: own };
    const sent = serveRun({ mode: "signal", config });
    open(`/launch?rerun=${RUN}`);
    await form();
    expect(spreadMode("Number")).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByRole("textbox", { name: "costs.spread_points" })).toHaveValue("7");
    expect(screen.getByRole("textbox", { name: "costs.commission_per_lot" })).toHaveValue("3.5");
    await userEvent.click(runButton());
    await waitFor(() => expect(posts(sent)).toHaveLength(1));
    expect(JSON.stringify(posts(sent)[0]?.body)).not.toContain("costs");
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

// fixes-2026-12-13: a type like `margin_zone_e50` (`config_model`): fixed `timeframes`, a boolean
// with default On, a spread with no default and a floor with default 0, three risk modes.
const MZ_SCHEMA = {
  $defs: {
    Costs: {
      additionalProperties: false,
      properties: {
        spread_points: {
          anyOf: [
            { minimum: 0, type: "integer" },
            { const: "bar", type: "string" },
          ],
          description: "Spread",
        },
        min_spread_points: { default: 0, description: "Floor", minimum: 0, type: "integer" },
      },
      required: ["spread_points"],
      type: "object",
    },
    Params: {
      additionalProperties: false,
      properties: {
        take_profit: {
          default: "mz0",
          description: "Take profit",
          enum: ["mz0", "mz100"],
          type: "string",
          "x-category": "Exit",
        },
        early_exit: {
          default: true,
          description: "Close after two adverse daily closes",
          type: "boolean",
          "x-category": "Exit",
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
            mode: { const: "money", description: "How volume is set" },
            money: { description: "USD", exclusiveMinimum: 0, type: "number" },
          },
          required: ["mode", "money"],
          type: "object",
        },
      ],
    },
  },
  properties: {
    type: { const: "margin_zone_e50", type: "string" },
    instruments: { items: { type: "string" }, maxItems: 1, minItems: 1, type: "array" },
    timeframes: {
      items: { enum: ["M1", "H4"] },
      maxItems: 2,
      minItems: 2,
      type: "array",
      uniqueItems: true,
    },
    costs: { $ref: "#/$defs/Costs" },
    params: { $ref: "#/$defs/Params" },
    risk: { $ref: "#/$defs/Risk" },
    period: { type: "object" },
    // fixes-2026-12-13 AC-22: the type's default datasets.
    datasets: {
      default: ["cme_margins", "trading_calendar"],
      items: { type: "string" },
      type: "array",
    },
  },
  required: ["type", "instruments", "timeframes", "costs", "params"],
  type: "object",
};

const EURUSD_A = {
  type: "margin_zone_e50",
  instruments: ["EURUSD"],
  timeframes: ["M1", "H4"],
  risk: { volume: 1.0 },
  costs: { spread_points: "bar", min_spread_points: 4 },
  params: { take_profit: "mz100", early_exit: false },
  datasets: ["cme_margins"],
  period: { from: "2020-10-01", to: "2026-09-30" },
};

/** The Launch page's reads with `margin_zone_e50` and its configs `eurusd_a`, `eurusd_c_money`. */
const serveMz = (replies: Record<string, Reply | Reply[]> = {}) =>
  serve({
    "GET /api/v1/strategy-types": json({
      types: [
        { type: "demo", version: 2, description: "Demo", config_schema: SCHEMA },
        { type: "margin_zone_e50", version: 2, description: "MZ", config_schema: MZ_SCHEMA },
      ],
    }),
    "GET /api/v1/strategies/margin_zone_e50/eurusd_a": json(EURUSD_A),
    "GET /api/v1/strategies/margin_zone_e50/eurusd_c_money": json({
      ...EURUSD_A,
      risk: { mode: "money", money: 1000 },
      params: { take_profit: "mz0", early_exit: true },
    }),
    ...replies,
  });

const mzForm = () => screen.findByRole("checkbox", { name: "params.early_exit" });
const button = (key: string, name: string | RegExp) =>
  within(row(key)).queryByRole("button", { name });
const UNDO = /^Undo edit: back to/;
const SET = /^Set to default: /;

// AC-1–AC-3, AC-6, 6.2, 6.3
describe("a type's defaults with fixed timeframes", () => {
  it("shows the fixed value as text, names the type's default and sends M1 + H4 and its datasets (AC-3)", async () => {
    const sent = serveMz({ "POST /api/v1/jobs": json({ ...job(), status: "queued" }, 201) });
    const router = open("/launch?type=margin_zone_e50");
    await mzForm();
    const tf = within(row("timeframes"));
    expect(row("timeframes")).toHaveTextContent("M1 + H4");
    expect(row("timeframes")).toHaveTextContent("Fixed by margin_zone_e50");
    expect(tf.queryByRole("button")).toBeNull();
    expect(tf.queryByRole("combobox")).toBeNull();
    expect(tf.queryByRole("textbox")).toBeNull();
    expect(row("timeframes")).not.toHaveTextContent("Sent as it is");
    expect(row("params.early_exit")).toHaveTextContent("margin_zone_e50 default: On");
    expect(row("costs.spread_points")).toHaveTextContent("margin_zone_e50 default: none"); // 6.6
    expect(row("period.from")).toHaveTextContent("margin_zone_e50 default: none · broker days");
    // 6.2: untouched defaults: nothing edited, no row buttons, Undo all edits off
    expect(document.body).not.toHaveTextContent("edited");
    expect(screen.queryByRole("button", { name: UNDO })).toBeNull();
    expect(screen.queryByRole("button", { name: SET })).toBeNull();
    expect(screen.getByRole("button", { name: "Undo all edits" })).toBeDisabled();
    // 6.18: the type's default datasets, each at Latest, their aside naming no default
    for (const name of ["cme_margins", "trading_calendar"]) {
      expect(screen.getByRole("combobox", { name })).toHaveDisplayValue(
        /^Latest when the run starts/,
      );
      expect(row(name)).toHaveTextContent("margin_zone_e50 default: none");
    }

    // 6.3: switched away from its default: edited and Undo edit only (AC-10)
    await userEvent.click(screen.getByRole("checkbox", { name: "params.early_exit" }));
    expect(row("params.early_exit")).toHaveTextContent("edited");
    expect(button("params.early_exit", "Undo edit: back to On")).toBeInTheDocument();
    expect(button("params.early_exit", SET)).toBeNull();
    await userEvent.click(screen.getByRole("checkbox", { name: "params.early_exit" }));

    // The type gives no instrument or spread: pick them, set the period, and Run sends M1 + H4.
    await screen.findByRole("option", { name: "EURUSD" });
    await userEvent.selectOptions(screen.getByRole("combobox", { name: "instruments" }), "EURUSD");
    await userEvent.click(button("costs.spread_points", "bar") as HTMLElement);
    await userEvent.type(screen.getByRole("textbox", { name: "period.from" }), "2025-10-01");
    await userEvent.type(screen.getByRole("textbox", { name: "period.to" }), "2026-09-30");
    expect(runButton()).toBeEnabled();
    await userEvent.click(runButton());
    await waitFor(() => expect(router.state.location.pathname).toBe(`/jobs/${JOB}`));
    expect(posts(sent)[0]?.body).toEqual({
      config: {
        type: "margin_zone_e50",
        instruments: ["EURUSD"],
        timeframes: ["M1", "H4"],
        risk: { mode: "fixed", volume: 1 },
        costs: { spread_points: "bar", min_spread_points: 0 },
        params: { take_profit: "mz0", early_exit: true },
        period: { from: "2025-10-01", to: "2026-09-30" },
        datasets: ["cme_margins", "trading_calendar"],
      },
      from: "2025-10-01",
      to: "2026-09-30",
    });
  });
});

// AC-8–AC-10, 6.1, 6.4–6.6
describe("a config's rows", () => {
  it("6.1, 6.5: a config's Off beside the type's On: Set to default, then Undo edit", async () => {
    serveMz();
    open("/launch?config=margin_zone_e50/eurusd_a");
    const box = await mzForm();
    expect(box).not.toBeChecked();
    expect(row("params.early_exit")).toHaveTextContent("Off");
    expect(row("params.early_exit")).toHaveTextContent("margin_zone_e50 default: On");
    expect(row("params.early_exit")).not.toHaveTextContent("edited");
    expect(button("params.early_exit", UNDO)).toBeNull();
    const set = button("params.early_exit", "Set to default: On") as HTMLElement;
    expect(set).toHaveAttribute("title", "Set to default: On");

    await userEvent.click(set);
    expect(box).toBeChecked();
    expect(row("params.early_exit")).toHaveTextContent("edited");
    expect(button("params.early_exit", SET)).toBeNull();
    const undo = button("params.early_exit", "Undo edit: back to Off") as HTMLElement;
    expect(undo).toHaveAttribute("title", "Undo edit: back to Off");
    await userEvent.click(undo);
    expect(box).not.toBeChecked();
    expect(row("params.early_exit")).not.toHaveTextContent("edited");
  });

  it("6.4: a typed floor shows Undo edit back to 4 and Set to default 0", async () => {
    serveMz();
    open("/launch?config=margin_zone_e50/eurusd_a");
    await mzForm();
    const floor = screen.getByRole("textbox", { name: "costs.min_spread_points" });
    expect(floor).toHaveValue("4");
    await userEvent.clear(floor);
    await userEvent.type(floor, "6");
    expect(row("costs.min_spread_points")).toHaveTextContent("edited");
    expect(button("costs.min_spread_points", "Set to default: 0")).toBeInTheDocument();
    await userEvent.click(button("costs.min_spread_points", "Undo edit: back to 4") as HTMLElement);
    expect(floor).toHaveValue("4");
    await userEvent.clear(floor);
    await userEvent.type(floor, "6");
    await userEvent.click(button("costs.min_spread_points", "Set to default: 0") as HTMLElement);
    expect(floor).toHaveValue("0");
    expect(button("costs.min_spread_points", "Undo edit: back to 4")).toBeInTheDocument();
  });

  it("6.6: a field with no type default never offers Set to default", async () => {
    serveMz();
    open("/launch?config=margin_zone_e50/eurusd_a");
    await mzForm();
    expect(row("costs.spread_points")).toHaveTextContent("margin_zone_e50 default: none");
    await userEvent.click(button("costs.spread_points", "Number") as HTMLElement);
    expect(row("costs.spread_points")).toHaveTextContent("edited");
    expect(button("costs.spread_points", "Undo edit: back to bar")).toBeInTheDocument();
    expect(button("costs.spread_points", SET)).toBeNull();
  });
});

// AC-22, AC-23, 6.18
describe("a config that leaves datasets out", () => {
  it("starts from the type's default datasets at Latest, unedited, and sends no datasets override", async () => {
    const { datasets: _, ...withoutDatasets } = EURUSD_A;
    const sent = serveMz({
      "GET /api/v1/strategies/margin_zone_e50/eurusd_b": json(withoutDatasets),
      "POST /api/v1/jobs": json({ ...job(), status: "queued" }, 201),
    });
    const router = open("/launch?config=margin_zone_e50/eurusd_b");
    await mzForm();
    for (const name of ["cme_margins", "trading_calendar"]) {
      expect(screen.getByRole("combobox", { name })).toHaveDisplayValue(
        /^Latest when the run starts/,
      );
      expect(row(name)).not.toHaveTextContent("edited");
    }
    expect(document.body).not.toHaveTextContent("edited");
    expect(screen.getByRole("button", { name: "Undo all edits" })).toBeDisabled();

    await userEvent.click(runButton());
    await waitFor(() => expect(router.state.location.pathname).toBe(`/jobs/${JOB}`));
    expect(posts(sent)[0]?.body).toEqual({
      strategy: "margin_zone_e50/eurusd_b",
      from: "2020-10-01",
      to: "2026-09-30",
    });
  });
});

// AC-7, 6.7
describe("the risk mode", () => {
  it("restores the opened mode's values when it comes back, the type's default otherwise", async () => {
    serveMz();
    open("/launch?config=margin_zone_e50/eurusd_c_money");
    await mzForm();
    expect(screen.getByRole("textbox", { name: "risk.money" })).toHaveValue("1000");
    await userEvent.click(button("risk.mode", "fixed") as HTMLElement);
    expect(screen.getByRole("textbox", { name: "risk.volume" })).toHaveValue("1");
    await userEvent.click(button("risk.mode", "money") as HTMLElement);
    expect(screen.getByRole("textbox", { name: "risk.money" })).toHaveValue("1000");
    expect(row("risk.money")).not.toHaveTextContent("Required");
  });
});

// 6.8
describe("a choice of timeframes", () => {
  it("starts empty from defaults and keeps Run disabled until one is picked", async () => {
    const schema = {
      ...SCHEMA,
      $defs: { ...SCHEMA.$defs, Timeframe: { enum: ["M1", "H1"], type: "string" } },
      properties: {
        ...SCHEMA.properties,
        timeframes: {
          items: { $ref: "#/$defs/Timeframe" },
          maxItems: 1,
          minItems: 1,
          type: "array",
          uniqueItems: true,
        },
      },
      required: [...SCHEMA.required, "timeframes"],
    };
    serve({
      "GET /api/v1/strategy-types": json({
        types: [{ type: "demo", version: 2, description: "Demo", config_schema: schema }],
      }),
    });
    open("/launch?type=demo");
    await form();
    await screen.findByRole("option", { name: "EURUSD" });
    await userEvent.selectOptions(screen.getByRole("combobox", { name: "instruments" }), "EURUSD");
    await userEvent.type(screen.getByRole("textbox", { name: "period.from" }), "2021-01-04");
    await userEvent.type(screen.getByRole("textbox", { name: "period.to" }), "2021-06-30");
    expect(row("timeframes")).toHaveTextContent("Required: the schema gives no default");
    expect(button("timeframes", "M1")).toHaveAttribute("aria-pressed", "false");
    expect(runButton()).toBeDisabled();
    await userEvent.click(button("timeframes", "M1") as HTMLElement);
    expect(runButton()).toBeEnabled();
  });
});

// AC-11, 6.13, D-6
describe("Edit and run again from a config", () => {
  it("marks the job's values edited; Undo edit and Undo all edits go back to the config", async () => {
    serveMz({
      [`GET /api/v1/jobs/${JOB}`]: json(
        job({
          strategy: "margin_zone_e50/eurusd_a",
          overrides: { params: { early_exit: true } },
          from: "2025-10-01",
          to: "2026-09-30",
        }),
      ),
    });
    open(`/launch?job=${JOB}`);
    const box = await mzForm();
    const from = screen.getByRole("textbox", { name: "period.from" });
    expect(box).toBeChecked();
    expect(row("params.early_exit")).toHaveTextContent("edited");
    expect(from).toHaveValue("2025-10-01");
    expect(row("period.from")).toHaveTextContent("edited");
    expect(button("period.from", "Undo edit: back to 2020-10-01")).toBeInTheDocument();
    expect(button("period.from", SET)).toBeNull();

    await userEvent.click(button("params.early_exit", "Undo edit: back to Off") as HTMLElement);
    expect(box).not.toBeChecked();
    await userEvent.click(screen.getByRole("checkbox", { name: "params.early_exit" }));
    await userEvent.click(screen.getByRole("button", { name: "Undo all edits" }));
    expect(box).not.toBeChecked();
    expect(from).toHaveValue("2020-10-01");
    expect(document.body).not.toHaveTextContent("edited");
    expect(screen.getByRole("button", { name: "Undo all edits" })).toBeDisabled();
  });
});
