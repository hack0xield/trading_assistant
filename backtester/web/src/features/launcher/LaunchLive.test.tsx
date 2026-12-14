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

function serve(account: Response | "throw" = json(ACCOUNT)) {
  const urls: string[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (request: Request) => {
      const url = new URL(request.url);
      urls.push(`${request.method} ${url.pathname}`);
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
          types: [{ type: "demo", version: 2, description: "Demo", config_schema: SCHEMA }],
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
        "/api/v1/runs": json({ runs: [], total: 0 }),
      };
      const reply = routes[url.pathname] ?? json({ detail: "no stub" }, 404);
      if (reply === "throw") throw new TypeError("network");
      return reply.clone();
    }),
  );
  return urls;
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
const field = (key: string) => document.querySelector(`[data-key="${key}"]`);
const startButton = (name: RegExp) => screen.getByRole("button", { name });

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

// AC-1
describe("mode segments", () => {
  it("AC-1 shows Backtest · Live · Signal with Backtest pressed and a line, none on a rerun", async () => {
    serve();
    open("/launch?type=demo");
    expect(await segment("Backtest")).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByRole("button", { name: "Live" })).toHaveAttribute("aria-pressed", "false");
    expect(screen.getByRole("button", { name: "Signal" })).toBeInTheDocument();
    expect(screen.getByText(/Replays the period/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Live" }));
    expect(screen.getByText(/Places real orders on the demo account/)).toBeInTheDocument();
  });

  it("AC-1 presses Live for ?mode=live", async () => {
    serve();
    open("/launch?type=demo&mode=live");
    expect(await segment("Live")).toHaveAttribute("aria-pressed", "true");
    expect(await screen.findByRole("button", { name: "Start live run…" })).toBeInTheDocument();
  });
});

// AC-3
describe("switching", () => {
  it("AC-3 keeps values, edited marks, errors and the edited count across segments", async () => {
    serve();
    open("/launch?type=demo");
    const depth = await screen.findByRole("textbox", { name: "params.depth" });
    await userEvent.clear(depth);
    await userEvent.type(depth, "1");
    expect(await screen.findByText(/2 to 100/, { selector: "p.text-error" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Live" }));
    await userEvent.click(screen.getByRole("button", { name: "Signal" }));
    expect(screen.getByRole("textbox", { name: "params.depth" })).toHaveValue("1");
    expect(within(field("params.depth") as HTMLElement).getByText("edited")).toBeInTheDocument();
    expect(screen.getByText(/to fix before Run/)).toBeInTheDocument();
    expect(screen.getAllByText(/1 fields/).length).toBeGreaterThan(0);
    await userEvent.click(screen.getByRole("button", { name: "Backtest" }));
    expect(screen.getByRole("textbox", { name: "params.depth" })).toHaveValue("1");
  });
});

// AC-4
describe("period", () => {
  it("AC-4 shows one read-only row in place of period.from and period.to", async () => {
    serve();
    open("/launch?type=demo&mode=live");
    expect(
      await screen.findByText(/trades from the first bar that closes after Start/),
    ).toBeInTheDocument();
    expect(screen.queryByRole("textbox", { name: "period.from" })).toBeNull();
    expect(screen.queryByRole("textbox", { name: "period.to" })).toBeNull();
  });
});

// AC-5, AC-6
describe("groups", () => {
  it("AC-5 keeps the account balance editable and says what it sizes", async () => {
    serve();
    open("/launch?type=demo&mode=signal");
    expect(await screen.findByRole("textbox", { name: "account.balance" })).toBeEnabled();
    expect(screen.getByText(/sizes its orders from this balance/)).toBeInTheDocument();
  });

  it("AC-6 replaces Costs by one row in Live and keeps it editable in Signal", async () => {
    serve();
    open("/launch?type=demo&mode=live");
    expect(
      await screen.findByText(/pays the broker's real spread and commission/),
    ).toBeInTheDocument();
    expect(screen.queryByRole("textbox", { name: "costs.commission" })).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "Signal" }));
    expect(screen.getByRole("textbox", { name: "costs.commission" })).toBeEnabled();
    expect(screen.queryByText(/pays the broker's real spread/)).toBeNull();
  });
});

// AC-7, AC-8
describe("account check", () => {
  it("AC-7 shows the account and ✓ Demo account for a demo hedging account", async () => {
    const urls = serve();
    open("/launch?type=demo&mode=live");
    expect(await screen.findByText("✓ Demo account")).toBeInTheDocument();
    expect(screen.getAllByText("MetaQuotes-Demo").length).toBeGreaterThan(0);
    expect(screen.getAllByText("5051234").length).toBeGreaterThan(0);
    await userEvent.click(screen.getByRole("button", { name: "Signal" }));
    expect(screen.queryByText("✓ Demo account")).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "Live" }));
    expect(urls.filter((u) => u === "GET /api/v1/mt5/account")).toHaveLength(1);
  });

  it("AC-8 names the refusal and keeps Start live run… disabled", async () => {
    serve(json({ ...ACCOUNT, margin_mode: "netting" }));
    open("/launch?type=demo&mode=live");
    expect(await screen.findAllByText(/A netting account/)).not.toHaveLength(0);
    expect(startButton(/Start live run…/)).toBeDisabled();
    await userEvent.click(screen.getByRole("button", { name: "Signal" }));
    expect(startButton(/Start signal run…/)).toBeEnabled();
  });

  it("AC-8 refuses a real account too", async () => {
    serve(json({ ...ACCOUNT, trade_mode: "real" }));
    open("/launch?type=demo&mode=live");
    expect(await screen.findAllByText(/Not a demo account/)).not.toHaveLength(0);
    expect(startButton(/Start live run…/)).toBeDisabled();
  });
});

// AC-9
describe("signals", () => {
  it("AC-9 is Off in Live and editable, On and fixed in Signal", async () => {
    serve();
    open("/launch?type=demo&mode=live");
    const box = await screen.findByRole("checkbox", {
      name: "Send trade signals to the assistant",
    });
    expect(box).not.toBeChecked();
    await userEvent.click(box);
    expect(box).toBeChecked();
    await userEvent.click(screen.getByRole("button", { name: "Signal" }));
    const fixed = screen.getByRole("checkbox", { name: "Send trade signals to the assistant" });
    expect(fixed).toBeChecked();
    expect(fixed).toHaveAttribute("aria-disabled", "true");
  });
});

// AC-10, AC-11
describe("summary", () => {
  it("AC-10 shows the account in place of the period and the start button", async () => {
    serve();
    open("/launch?config=demo/eurusd_c&mode=signal");
    const panel = (await screen.findByRole("button", { name: "Start signal run…" })).closest(
      "aside",
    );
    expect(panel).not.toBeNull();
    const summary = within(panel as HTMLElement);
    expect(summary.getByText("demo v2 / eurusd_c")).toBeInTheDocument();
    expect(summary.getByText(/EURUSD/)).toBeInTheDocument();
    expect(await summary.findByText(/MetaQuotes-Demo · 5051234 · demo/)).toBeInTheDocument();
    expect(summary.queryByText("Period")).toBeNull();
    expect(summary.getByText("Risk")).toBeInTheDocument();
    expect(summary.getByText("Edited")).toBeInTheDocument();
  });

  it("AC-11 needs no period to start, but still checks the other fields", async () => {
    serve();
    open("/launch?type=demo&mode=live");
    const button = await screen.findByRole("button", { name: "Start live run…" });
    await waitFor(() => expect(button).toBeEnabled());
    const depth = screen.getByRole("textbox", { name: "params.depth" });
    await userEvent.clear(depth);
    await userEvent.type(depth, "1");
    expect(button).toBeDisabled();
  });
});
