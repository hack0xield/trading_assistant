import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { Run, Trade } from "@/api/queries";
import { I18nProvider } from "@/lib/i18n";
import { RunTabs, type TabId } from "./RunTabs";

const RUN_ID = "01JFZ8M3QK7T2V9C4XWB6N5RDX";
const run = { record: { instrument: { symbol: "EURUSD", digits: 5 } } } as unknown as Run;

const trade = (n: number, over: Partial<Trade> = {}): Trade => ({
  number: n,
  direction: "long",
  entry_time: "2023-03-13T03:00:00Z",
  entry_price: 1.06644,
  exit_time: "2023-03-20T11:20:00Z",
  exit_price: 1.07418,
  volume: 1,
  points: 774,
  usd: 758.4,
  exit_reason: "take_profit",
  initial_sl: null,
  initial_tp: null,
  ambiguous: false,
  r: 1.52,
  ...over,
});

type Answers = {
  trades?: { trades: Trade[]; total: number } | number;
  orders?: unknown | number;
  signals?: { signals: unknown[]; total: number } | number;
};

const json = (body: unknown) =>
  new Response(JSON.stringify(body), {
    status: 200,
    headers: { "content-type": "application/json" },
  });

function serve(a: Answers) {
  const noOrders = {
    orders: {
      order_id: [],
      time: [],
      event: [],
      type: [],
      side: [],
      volume: [],
      price: [],
      sl: [],
      tp: [],
      expires: [],
      oco: [],
      fill_price: [],
      reason: [],
    },
    total: 0,
  };
  const log = { recorded: true, counts: { info: 3, warning: 2, error: 1 }, log: [], total: 6 };
  const fetch = vi.fn((request: Request) => {
    const name = new URL(request.url).pathname.split("/").pop() as keyof Answers | "log";
    if (name === "log") return json(log);
    const answer = (name === "orders" ? (a.orders ?? noOrders) : a[name]) ?? {
      [name]: [],
      total: 0,
    };
    return typeof answer === "number" ? new Response("{}", { status: answer }) : json(answer);
  });
  vi.stubGlobal("fetch", fetch);
  return fetch;
}

function Harness({ onOpenTab = vi.fn(), ...rest }: Partial<Parameters<typeof RunTabs>[0]>) {
  const [tab, setTab] = useState<TabId>("trades");
  return (
    <RunTabs
      runId={RUN_ID}
      run={run}
      zone="UTC"
      tab={tab}
      onOpenTab={(x) => {
        onOpenTab(x);
        setTab(x);
      }}
      {...rest}
    />
  );
}

function show(props: Partial<Parameters<typeof RunTabs>[0]> = {}) {
  return render(
    <I18nProvider>
      <QueryClientProvider
        client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
      >
        <Harness {...props} />
      </QueryClientProvider>
    </I18nProvider>,
  );
}

afterEach(() => vi.unstubAllGlobals());

// B2-run-panels AC-20, AC-21, AC-29
describe("RunTabs", () => {
  it("opens Trades first with counts, local times, digits and a selectable row", async () => {
    serve({ trades: { trades: [trade(1, { ambiguous: true })], total: 42 } });
    const onSelectTrade = vi.fn();
    show({ onSelectTrade });
    const trades = await screen.findByRole("tab", { name: /Trades\s*42/ });
    expect(trades).toHaveAttribute("aria-selected", "true");
    await waitFor(() =>
      expect(screen.getByRole("tab", { name: /Log\s*6\s*⚠ 2\s*✕ 1/ })).toBeTruthy(),
    );
    expect(screen.getByText("Times in UTC · click a row to show it on the chart")).toBeTruthy();
    const row = await screen.findByText("2023-03-13 03:00");
    expect(screen.getByText("1.06644")).toBeTruthy();
    expect(screen.getByText("+758.40")).toBeTruthy();
    expect(screen.getByText("+1.52R")).toBeTruthy();
    expect(screen.getByText(/⚠ ambiguous/)).toBeTruthy();
    expect(screen.getByText("1–42 of 42")).toBeTruthy();
    await userEvent.click(row);
    expect(onSelectTrade).toHaveBeenCalledWith(expect.objectContaining({ number: 1 }));
    onSelectTrade.mockClear();
    row.closest("tr")?.focus();
    await userEvent.keyboard("{Enter}");
    expect(onSelectTrade).toHaveBeenCalledTimes(1);
  });

  it("pages by 50", async () => {
    const fetch = serve({ trades: { trades: [trade(51)], total: 120 } });
    show();
    await screen.findByText("2023-03-13 03:00");
    await userEvent.click(screen.getByRole("button", { name: "Next page" }));
    await waitFor(() =>
      expect(fetch.mock.calls.some(([r]) => new URL(r.url).search.includes("offset=50"))).toBe(
        true,
      ),
    );
  });

  // AC-30, AC-31
  it("shows the empty texts and Open signals › opens Signals", async () => {
    serve({});
    const onOpenTab = vi.fn();
    show({ onOpenTab });
    expect(await screen.findByText("No trades in this run.")).toBeTruthy();
    await userEvent.click(screen.getByRole("button", { name: "Open signals ›" }));
    expect(onOpenTab).toHaveBeenCalledWith("signals");
    expect(await screen.findByText("No signals in this run.")).toBeTruthy();
    await userEvent.click(screen.getByRole("tab", { name: /Orders/ }));
    expect(await screen.findByText("No orders in this run.")).toBeTruthy();
  });

  // AC-34
  it("shows its own error strip with the status and Retry", async () => {
    const fetch = serve({ signals: 500 });
    show();
    await userEvent.click(await screen.findByRole("tab", { name: /Signals/ }));
    const strip = await screen.findByRole("alert");
    expect(strip).toHaveTextContent("Could not load signals: 500");
    const before = fetch.mock.calls.length;
    await userEvent.click(within(strip).getByRole("button", { name: "Retry" }));
    await waitFor(() => expect(fetch.mock.calls.length).toBeGreaterThan(before));
    expect(screen.getByRole("tab", { name: /Trades/ })).toBeTruthy();
  });

  // AC-37
  it("shows two-line rows below 768 px", async () => {
    vi.stubGlobal("matchMedia", () => ({
      matches: true,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
    }));
    serve({
      trades: { trades: [trade(7, { direction: "short", exit_reason: "stop_loss" })], total: 1 },
    });
    show();
    const row = await screen.findByRole("button", { name: /#7 ▼ Short · Stop loss/ });
    expect(row).toHaveTextContent("1.06644 → 1.07418");
    expect(row).toHaveTextContent("+774 pts · +1.52R");
    expect(screen.queryByRole("table")).toBeNull();
  });
});
