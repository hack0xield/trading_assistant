import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { createMemoryRouter, RouterProvider } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import { I18nProvider } from "@/lib/i18n";
import { routes } from "@/routes";

const SCHEMA = {
  properties: {
    type: { const: "demo", type: "string" },
    instruments: {
      default: ["EURUSD"],
      items: { type: "string" },
      maxItems: 1,
      minItems: 1,
      type: "array",
    },
    costs: {
      type: "object",
      properties: {
        commission: { default: 3.5, description: "Per lot", minimum: 0, type: "number" },
      },
    },
    account: {
      type: "object",
      properties: {
        balance: { default: 10000, description: "Starting balance", minimum: 1, type: "number" },
      },
    },
    params: {
      type: "object",
      properties: {
        depth: { default: 12, description: "Depth", minimum: 2, maximum: 100, type: "integer" },
      },
    },
    period: { type: "object" },
    datasets: { items: { type: "string" }, type: "array" },
  },
  required: ["type", "instruments"],
  type: "object",
};

const CONFIG = {
  type: "demo",
  instruments: ["EURUSD"],
  period: { from: "2020-10-01", to: "2026-09-30" },
};

const ACCOUNT = {
  login: 5051234,
  server: "MetaQuotes-Demo",
  trade_mode: "demo",
  margin_mode: "hedging",
  leverage: 100,
  currency: "USD",
  balance: 10234.5,
  equity: 10300.25,
};

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });

const STARTED = "01JFZ8M3QK7T2V9C4XWB6N5RDB";
// A live run as the API answers it once its page exists: no bar, no chart (live-start AC-9, AC-10).
const STARTED_RUN = {
  record: {
    run_id: STARTED,
    created_utc: "2026-12-15T10:00:00Z",
    strategy: { type: "demo", version: 2, name: "eurusd_c" },
    requester: "admin",
    mode: "live",
    status: "running",
    engine_version: "1",
    app_version: "1a2b3c4",
    account: { login: 5051234, server: "MetaQuotes-Demo" },
    broker_profile: { id: "metaquotes-demo", sha256: "a".repeat(64) },
    instrument: { symbol: "EURUSD", digits: 5, contract_size: 100000, currency_profit: "USD" },
    timeframe: "M1",
    period: {
      from: "2026-12-15",
      to: "2026-12-15",
      start_utc: "2026-12-15T10:00:00Z",
      end_utc: "2026-12-15T10:00:00Z",
    },
    config: { type: "demo" },
    config_sha256: "b".repeat(64),
    seed: 0,
    bars: { count: 0, first_utc: null, last_utc: null, sha256: "c".repeat(64) },
  },
  metrics: {
    trades: 0,
    wins: 0,
    win_rate: null,
    net_points: 0,
    net_usd: 0,
    starting_balance: 10000,
    final_balance: 10000,
    max_drawdown_points: 0,
    max_drawdown_usd: 0,
  },
  chart: false,
  refused_orders: [],
  position: null,
  terminal_off_since: null,
  stop_requested: null,
};

type Posted = { path: string; body: unknown };
const RUNNING = {
  runs: [
    {
      run_id: "01JFZ8M3QK7T2V9C4XWB6N5RDA",
      type: "demo",
      strategy: "gbpusd_a",
      mode: "signal",
      status: "running",
      created_utc: "2026-12-14T10:00:00Z",
    },
  ],
  total: 1,
};

// As the strategy types give it: `costs.spread_points` required, with no default (D-8).
const SPREAD_SCHEMA = {
  ...SCHEMA,
  properties: {
    ...SCHEMA.properties,
    costs: {
      type: "object",
      properties: {
        spread_points: { description: "Spread", minimum: 0, type: "integer" },
        ...SCHEMA.properties.costs.properties,
      },
      required: ["spread_points"],
    },
  },
  required: ["type", "instruments", "costs"],
};

function serve(
  account: Response | "throw" = json(ACCOUNT),
  start: (body: unknown) => Response | Promise<Response> | "throw" = () =>
    json({ run_id: "01JFZ8M3QK7T2V9C4XWB6N5RDB", link: null }, 201),
  schema: object = SCHEMA,
) {
  const urls: string[] = [];
  vi.stubGlobal(
    "EventSource",
    class {
      close() {}
      addEventListener() {}
    },
  );
  const posted: Posted[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (request: Request) => {
      const url = new URL(request.url);
      urls.push(`${request.method} ${url.pathname}`);
      if (request.method === "POST") {
        const body = JSON.parse(await request.text());
        posted.push({ path: url.pathname, body });
        const out = await start(body);
        if (out === "throw") throw new TypeError("network");
        return out;
      }
      const routes: Record<string, Response | "throw"> = {
        "/api/v1/access": json({ writes: true }),
        "/api/v1/strategies": json({
          types: [
            {
              type: "demo",
              version: 2,
              runs: 0,
              strategies: [
                { name: "eurusd_c", config: "x", runs: 0, tier: "untested", saved: false },
              ],
            },
          ],
        }),
        "/api/v1/strategy-types": json({
          types: [{ type: "demo", version: 2, description: "Demo", config_schema: schema }],
        }),
        "/api/v1/strategies/demo/eurusd_c": json(CONFIG),
        "/api/v1/data/prices": json({
          profiles: [],
          profile: "p",
          profile_file: true,
          calendar: null,
          symbols: [{ symbol: "EURUSD" }],
          server_time: { zone: "Europe/Athens", shift_hours: 0 },
        }),
        "/api/v1/data/datasets": json({ datasets: [] }),
        "/api/v1/mt5/account": account,
        [`/api/v1/runs/${STARTED}`]: json(STARTED_RUN),
        "/api/v1/runs": json(
          url.searchParams.get("running") === "true" ? RUNNING : { runs: [], total: 0 },
        ),
      };
      const reply = routes[url.pathname] ?? json({ detail: "no stub" }, 404);
      if (reply === "throw") throw new TypeError("network");
      return reply.clone();
    }),
  );
  return { urls, posted };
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

const segment = (name: string) => screen.findByRole("button", { name });

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

const dialog = () => screen.findByRole("dialog");

// AC-12, AC-13
describe("Demo account now panel", () => {
  it("AC-12 shows the terminal, account, balance, equity and the running runs", async () => {
    serve();
    open("/launch?type=demo&mode=live");
    const panel = await screen.findByRole("complementary", { name: "Demo account now" });
    const p = within(panel);
    expect(await p.findByText("MetaQuotes-Demo · 5051234")).toBeInTheDocument();
    expect(p.getByText(/connected · read /)).toBeInTheDocument();
    expect(p.getByText("10,234.50")).toBeInTheDocument();
    expect(p.getByText("10,300.25")).toBeInTheDocument();
    expect(await p.findByText("gbpusd_a · signal")).toBeInTheDocument();
    expect(p.getByText("Running now · 1")).toBeInTheDocument();
    expect(p.getByRole("link", { name: "Live now ›" })).toHaveAttribute("href", "/strategies");
    expect(p.getByText(/shares this account/)).toBeInTheDocument();
  });

  it("AC-12 shows no panel on a backtest", async () => {
    serve();
    open("/launch?type=demo");
    await segment("Backtest");
    expect(screen.queryByRole("complementary", { name: "Demo account now" })).toBeNull();
  });

  it("AC-13 says the terminal does not answer, with dashes, and the check says so", async () => {
    serve("throw");
    open("/launch?type=demo&mode=live");
    const panel = await screen.findByRole("complementary", { name: "Demo account now" });
    expect(await within(panel).findByText("not answering")).toBeInTheDocument();
    expect(within(panel).getAllByText("—")).toHaveLength(3);
    expect(screen.getAllByText("The account could not be checked").length).toBeGreaterThan(0);
    expect(screen.getByRole("button", { name: "Start live run…" })).toBeEnabled();
  });
});

// AC-14
describe("confirmation", () => {
  it("AC-14 asks before a live run and says it places real orders", async () => {
    const { posted } = serve();
    open("/launch?config=demo/eurusd_c&mode=live");
    const start = await screen.findByRole("button", { name: "Start live run…" });
    await waitFor(() => expect(start).toBeEnabled());
    await userEvent.click(start);
    const d = within(await dialog());
    expect(d.getByText("Start a live run on the demo account?")).toBeInTheDocument();
    expect(
      d.getByText(/demo\/eurusd_c places real orders on the demo account/),
    ).toBeInTheDocument();
    expect(d.getByRole("button", { name: "Cancel" })).toBeInTheDocument();
    expect(d.getByRole("button", { name: "Start live run" })).toBeInTheDocument();
    expect(posted).toHaveLength(0);
    await userEvent.click(d.getByRole("button", { name: "Cancel" }));
    expect(posted).toHaveLength(0);
  });

  it("AC-14 says a signal run places no orders", async () => {
    serve();
    open("/launch?config=demo/eurusd_c&mode=signal");
    await userEvent.click(await screen.findByRole("button", { name: "Start signal run…" }));
    const d = within(await dialog());
    expect(d.getByText("Start a signal run?")).toBeInTheDocument();
    expect(
      d.getByText(/sends a trade signal at each entry and places no orders/),
    ).toBeInTheDocument();
    expect(d.getByRole("button", { name: "Start signal run" })).toBeInTheDocument();
  });
});

// AC-15
describe("start body", () => {
  it("AC-15 sends strategy and the changed fields, with no period", async () => {
    const { posted } = serve();
    open("/launch?config=demo/eurusd_c&mode=live");
    const depth = await screen.findByRole("textbox", { name: "params.depth" });
    await userEvent.clear(depth);
    await userEvent.type(depth, "30");
    await userEvent.click(
      screen.getByRole("checkbox", { name: "Send trade signals to the assistant" }),
    );
    await userEvent.click(screen.getByRole("button", { name: "Start live run…" }));
    await userEvent.click(within(await dialog()).getByRole("button", { name: "Start live run" }));
    await waitFor(() => expect(posted).toHaveLength(1));
    expect(posted[0]?.path).toBe("/api/v1/live-runs");
    expect(posted[0]?.body).toEqual({
      mode: "live",
      signals: true,
      strategy: "demo/eurusd_c",
      overrides: { params: { depth: 30 } },
    });
  });

  it("AC-15 sends the whole config for a form from defaults, signals on for Signal", async () => {
    const { posted } = serve();
    open("/launch?type=demo&mode=signal");
    await userEvent.click(await screen.findByRole("button", { name: "Start signal run…" }));
    await userEvent.click(within(await dialog()).getByRole("button", { name: "Start signal run" }));
    await waitFor(() => expect(posted).toHaveLength(1));
    const body = posted[0]?.body as Record<string, unknown>;
    expect(body).toMatchObject({ mode: "signal", signals: true });
    expect(body.strategy).toBeUndefined();
    expect(body.config).toMatchObject({ type: "demo", instruments: ["EURUSD"] });
    expect((body.config as Record<string, unknown>).period).toBeUndefined();
    expect(body.from).toBeUndefined();
  });
});

// AC-51, D-8: Live neither checks nor sends Costs.
describe("Costs in Live", () => {
  const startLive = async () => {
    const button = await screen.findByRole("button", { name: "Start live run…" });
    await waitFor(() => expect(button).toBeEnabled());
    expect(screen.queryByText(/to fix before Run/)).toBeNull();
    await userEvent.click(button);
    await userEvent.click(within(await dialog()).getByRole("button", { name: "Start live run" }));
  };

  it("AC-51 starts a type's defaults with no spread in Live, sending no costs", async () => {
    const { posted } = serve(undefined, undefined, SPREAD_SCHEMA);
    open("/launch?type=demo");
    expect(await screen.findByText(/to fix before Run/)).toBeInTheDocument();
    await userEvent.click(await segment("Live"));
    await startLive();
    await waitFor(() => expect(posted).toHaveLength(1));
    const body = posted[0]?.body as Record<string, unknown>;
    expect(body).toMatchObject({ mode: "live", config: { type: "demo" } });
    expect(JSON.stringify(body)).not.toContain("costs");
  });

  it("AC-51 starts in Live after a Costs value was made invalid in Backtest", async () => {
    const { posted } = serve(undefined, undefined, SPREAD_SCHEMA);
    open("/launch?config=demo/eurusd_c");
    const spread = await screen.findByRole("textbox", { name: "costs.spread_points" });
    await userEvent.clear(spread);
    await userEvent.type(spread, "-1");
    const commission = screen.getByRole("textbox", { name: "costs.commission" });
    await userEvent.clear(commission);
    await userEvent.type(commission, "abc");
    expect(await screen.findByText(/to fix before Run/)).toBeInTheDocument();
    await userEvent.click(await segment("Live"));
    await startLive();
    await waitFor(() => expect(posted).toHaveLength(1));
    expect(posted[0]?.body).toEqual({ mode: "live", signals: false, strategy: "demo/eurusd_c" });
  });

  it("AC-51 still blocks Signal on the missing spread", async () => {
    serve(undefined, undefined, SPREAD_SCHEMA);
    open("/launch?type=demo&mode=signal");
    expect(await screen.findByText(/to fix before Run/)).toBeInTheDocument();
    expect(await screen.findByRole("button", { name: "Start signal run…" })).toBeDisabled();
  });
});

// AC-16, AC-19
describe("answers", () => {
  it("AC-16 disables the dialog's Start while the request has no answer", async () => {
    const { posted } = serve(json(ACCOUNT), () => new Promise<Response>(() => {}));
    open("/launch?type=demo&mode=live");
    const start = await screen.findByRole("button", { name: "Start live run…" });
    await waitFor(() => expect(start).toBeEnabled());
    await userEvent.click(start);
    const confirm = within(await dialog()).getByRole("button", { name: "Start live run" });
    await userEvent.click(confirm);
    await waitFor(() => expect(confirm).toBeDisabled());
    await userEvent.click(confirm);
    expect(posted).toHaveLength(1);
  });

  it("live-start AC-4 closes the dialog on 202, shows the detail with the run ID and opens no page", async () => {
    const { posted } = serve(json(ACCOUNT), () =>
      json(
        {
          run_id: "01JFZ8M3QK7T2V9C4XWB6N5RDB",
          link: null,
          detail:
            "run 01JFZ8M3QK7T2V9C4XWB6N5RDB is still starting; it will appear in Runs, Live now, when it opens",
        },
        202,
      ),
    );
    const router = open("/launch?type=demo&mode=live");
    const depth = await screen.findByRole("textbox", { name: "params.depth" });
    await userEvent.clear(depth);
    await userEvent.type(depth, "30");
    await userEvent.click(screen.getByRole("button", { name: "Start live run…" }));
    await userEvent.click(within(await dialog()).getByRole("button", { name: "Start live run" }));
    expect(
      await screen.findByText(
        "Run 01JFZ8M3QK7T2V9C4XWB6N5RDB is still starting; it will appear in Runs, Live now, when it opens",
      ),
    ).toBeInTheDocument();
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(screen.getByRole("textbox", { name: "params.depth" })).toHaveValue("30");
    expect(router.state.location.pathname).toBe("/launch");
    expect(posted).toHaveLength(1);
  });

  it("live-start AC-7 shows a 422's detail with the run ID and keeps the form", async () => {
    serve(json(ACCOUNT), () =>
      json({ detail: "run 01JFZ8M3QK7T2V9C4XWB6N5RDB failed to start: no broker profile" }, 422),
    );
    const router = open("/launch?type=demo&mode=live");
    await userEvent.click(await screen.findByRole("button", { name: "Start live run…" }));
    await userEvent.click(within(await dialog()).getByRole("button", { name: "Start live run" }));
    expect(
      await screen.findByText(
        "run 01JFZ8M3QK7T2V9C4XWB6N5RDB failed to start: no broker profile (HTTP 422)",
      ),
    ).toBeInTheDocument();
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(router.state.location.pathname).toBe("/launch");
  });

  it("AC-19 closes the dialog and opens the run on 201", async () => {
    serve();
    const router = open("/launch?type=demo&mode=live");
    const start = await screen.findByRole("button", { name: "Start live run…" });
    await waitFor(() => expect(start).toBeEnabled());
    await userEvent.click(start);
    await userEvent.click(within(await dialog()).getByRole("button", { name: "Start live run" }));
    await waitFor(() =>
      expect(router.state.location.pathname).toBe("/runs/01JFZ8M3QK7T2V9C4XWB6N5RDB"),
    );
  });

  it("live-start AC-2 opens the run of a 201 in the viewer, never the not-found page", async () => {
    const { urls } = serve();
    const router = open("/launch?type=demo&mode=live");
    const start = await screen.findByRole("button", { name: "Start live run…" });
    await waitFor(() => expect(start).toBeEnabled());
    await userEvent.click(start);
    await userEvent.click(within(await dialog()).getByRole("button", { name: "Start live run" }));
    await waitFor(() => expect(router.state.location.pathname).toBe(`/runs/${STARTED}`));
    await waitFor(() => expect(urls).toContain(`GET /api/v1/runs/${STARTED}`));
    expect((await screen.findAllByText(/eurusd_c/)).length).toBeGreaterThan(0);
    expect(screen.queryByText("No run with this ID")).toBeNull();
    expect(screen.queryByText("No run has this ID on this server.")).toBeNull();
  });
});

// AC-24
describe("errors", () => {
  it("AC-24 closes the dialog on a refusal, shows its detail and keeps the form", async () => {
    const { posted } = serve(json(ACCOUNT), () =>
      json({ detail: "the live service is not running" }, 503),
    );
    const router = open("/launch?type=demo&mode=live");
    const depth = await screen.findByRole("textbox", { name: "params.depth" });
    await userEvent.clear(depth);
    await userEvent.type(depth, "30");
    await userEvent.click(screen.getByRole("button", { name: "Start live run…" }));
    await userEvent.click(within(await dialog()).getByRole("button", { name: "Start live run" }));
    expect(
      await screen.findByText("the live service is not running (HTTP 503)"),
    ).toBeInTheDocument();
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(screen.getByRole("textbox", { name: "params.depth" })).toHaveValue("30");
    expect(router.state.location.pathname).toBe("/launch");
    expect(posted).toHaveLength(1);
  });

  it("AC-24 says the server did not answer when there is no answer", async () => {
    serve(json(ACCOUNT), () => "throw");
    const router = open("/launch?type=demo&mode=signal");
    await userEvent.click(await screen.findByRole("button", { name: "Start signal run…" }));
    await userEvent.click(within(await dialog()).getByRole("button", { name: "Start signal run" }));
    expect(await screen.findByText(/The server did not answer/)).toBeInTheDocument();
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(router.state.location.pathname).toBe("/launch");
  });
});
