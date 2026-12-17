import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { Run, Trade } from "@/api/queries";
import { I18nProvider } from "@/lib/i18n";
import { RunTabs } from "./RunTabs";
import { tradeKey } from "./TradesTable";

const RUN_ID = "01JFZ00000000000000000E2EA";
const run = { record: { instrument: { symbol: "EURUSD", digits: 5 } } } as unknown as Run;

const trade = (n: number): Trade => ({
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
  position_id: null,
  tag: null,
  r: 1.52,
});

const json = (body: unknown) =>
  new Response(JSON.stringify(body), { headers: { "content-type": "application/json" } });

/** A run that stores more trades over time: `store.trades` is its trade count now. */
function serve(store: { trades: number }) {
  const none = {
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
  };
  const fetch = vi.fn((request: Request) => {
    const url = new URL(request.url);
    const name = url.pathname.split("/").pop();
    const offset = Number(url.searchParams.get("offset") ?? 0);
    const desc = url.searchParams.get("sort") === "desc";
    if (name === "log")
      return json({ recorded: true, counts: { info: 4, warning: 0, error: 0 }, log: [], total: 4 });
    if (name === "orders") return json({ orders: none, total: 0 });
    if (name === "signals") return json({ signals: [], total: 0 });
    const n = store.trades;
    const ns = Array.from({ length: n }, (_, i) => (desc ? n - i : i + 1));
    return json({ trades: ns.slice(offset, offset + 50).map(trade), total: n });
  });
  vi.stubGlobal("fetch", fetch);
  return fetch;
}
const asked = (fetch: ReturnType<typeof serve>, name: string) =>
  fetch.mock.calls
    .map(([r]) => new URL(r.url))
    .filter((u) => u.pathname.endsWith(`/${name}`))
    .map((u) => `${u.searchParams.get("sort")} ${u.searchParams.get("offset")}`);

const counts = (trades: number) => ({
  trades,
  orders: 0,
  signals: 0,
  log: { info: 4, warning: 0, error: 0 },
});

function show(trades: number, extra: Partial<Parameters<typeof RunTabs>[0]> = {}) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const tree = (n: number, version: number) => (
    <I18nProvider>
      <QueryClientProvider client={client}>
        <RunTabs
          runId={RUN_ID}
          run={run}
          zone="UTC"
          tab="trades"
          onOpenTab={vi.fn()}
          newest
          live={{ version, counts: counts(n) }}
          {...extra}
        />
      </QueryClientProvider>
    </I18nProvider>
  );
  const view = render(tree(trades, 0));
  return { update: (n: number, version: number) => view.rerender(tree(n, version)) };
}

afterEach(() => vi.unstubAllGlobals());

describe("RunTabs of a live run", () => {
  it("AC-4: Trades, Orders, Signals and Log open newest first, and Log has no flip button", async () => {
    const fetch = serve({ trades: 3 });
    show(3);
    await waitFor(() => expect(asked(fetch, "log")).toContain("desc 0"));
    expect(asked(fetch, "trades")[0]).toBe("desc 0");
    expect(asked(fetch, "orders")[0]).toBe("desc 0");
    expect(asked(fetch, "signals")[0]).toBe("desc 0");
    await waitFor(() => expect(screen.getAllByRole("row")).toHaveLength(4));
    expect(screen.getAllByRole("row")[1]?.textContent).toMatch(/^3/);
  });

  it("AC-4: the Log tab has no flip button", async () => {
    serve({ trades: 3 });
    show(3, { tab: "log" });
    await screen.findByRole("group", { name: "Log level" });
    expect(screen.queryByRole("button", { name: /newest|oldest|sort/i })).toBeNull();
  });

  it("AC-2: an update reloads the first page, and the selected row stays selected", async () => {
    const store = { trades: 3 };
    const fetch = serve(store);
    const { update } = show(3, { selected: tradeKey({ number: 2 }) });
    await waitFor(() => expect(screen.getAllByRole("row")).toHaveLength(4));
    const selectedRow = () =>
      screen.getAllByRole("row").find((r) => r.getAttribute("data-selected") === "true");
    expect(selectedRow()?.textContent).toMatch(/^2/);
    store.trades = 4;
    update(4, 1);
    await waitFor(() => expect(screen.getAllByRole("row")).toHaveLength(5));
    expect(screen.getAllByRole("row")[1]?.textContent).toMatch(/^4/);
    expect(selectedRow()?.textContent).toMatch(/^2/);
    expect(asked(fetch, "trades").filter((k) => k === "desc 0")).toHaveLength(2);
  });

  it("AC-3: another page keeps its rows and takes its total from the counts", async () => {
    const store = { trades: 120 };
    const fetch = serve(store);
    const { update } = show(120);
    await screen.findAllByText("1–50 of 120");
    await userEvent.click(screen.getAllByRole("button", { name: "Next page" })[0] as HTMLElement);
    await screen.findAllByText("51–100 of 120");
    const before = asked(fetch, "trades").length;
    const firstRow = () => screen.getAllByRole("row")[1]?.textContent;
    const shown = firstRow();
    store.trades = 125;
    update(125, 1);
    await screen.findAllByText("51–100 of 125");
    expect(screen.getByRole("tab", { name: /Trades\s*125/ })).toBeTruthy();
    expect(firstRow()).toBe(shown);
    // Only the first page (not on screen) is marked stale: nothing asks again for this page.
    expect(asked(fetch, "trades")).toHaveLength(before);
  });
});
