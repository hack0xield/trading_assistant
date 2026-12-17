import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { Run, Trade } from "@/api/queries";
import { I18nProvider } from "@/lib/i18n";
import { RunTabs, type TabId } from "./RunTabs";

/** 60 trades by `sort` and `offset`, as the API answers them: numbers are places in file order. */
const SIXTY = (url: URL) => {
  const offset = Number(url.searchParams.get("offset") ?? 0);
  const desc = url.searchParams.get("sort") === "desc";
  const numbers = Array.from({ length: 60 }, (_, i) => (desc ? 60 - i : i + 1)).slice(
    offset,
    offset + 50,
  );
  return { trades: numbers.map((n) => trade(n)), total: 60 };
};
/** Places 1…total in file order, the 50 of one page by `sort` and `offset`. */
const places = (url: URL, total: number) => {
  const offset = Number(url.searchParams.get("offset") ?? 0);
  const desc = url.searchParams.get("sort") === "desc";
  return Array.from({ length: total }, (_, i) => (desc ? total - i : i + 1)).slice(
    offset,
    offset + 50,
  );
};
/** 70 order events; order n has `order_id` 1000 + n. */
const SEVENTY_ORDERS = (url: URL) => {
  const ns = places(url, 70);
  const none = ns.map(() => null);
  return {
    orders: {
      order_id: ns.map((n) => 1000 + n),
      time: ns.map((n) => 1678676400 + n * 60),
      event: ns.map(() => "placed"),
      type: ns.map(() => "buy_stop"),
      side: ns.map(() => "buy"),
      volume: ns.map(() => 1),
      price: ns.map(() => 1.06644),
      sl: none,
      tp: none,
      expires: none,
      oco: none,
      fill_price: none,
      reason: none,
    },
    total: 70,
  };
};
/** 70 signals numbered by their place in the file. */
const SEVENTY_SIGNALS = (url: URL) => ({
  signals: places(url, 70).map((n) => ({
    number: n,
    time: "2023-03-13T03:00:00Z",
    name: "breakout",
    price: 1.06644,
    text: null,
  })),
  total: 70,
});
const urls = (fetch: ReturnType<typeof serve>, name: string) =>
  fetch.mock.calls.map(([r]) => new URL(r.url)).filter((u) => u.pathname.endsWith(`/${name}`));
const lastOf = (fetch: ReturnType<typeof serve>, name: string) => urls(fetch, name).at(-1);
const narrowScreen = () =>
  vi.stubGlobal("matchMedia", () => ({
    matches: true,
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
  }));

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
  position_id: null,
  tag: null,
  r: 1.52,
  ...over,
});

type Answers = {
  trades?: { trades: Trade[]; total: number } | number | ((url: URL) => unknown | Promise<unknown>);
  orders?: unknown | number;
  signals?: { signals: unknown[]; total: number } | number | ((url: URL) => unknown);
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
    if (typeof answer === "function")
      return Promise.resolve(answer(new URL(request.url))).then(json);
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
    expect(screen.getAllByText("1–42 of 42")).toHaveLength(2);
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
    await userEvent.click(screen.getAllByRole("button", { name: "Next page" })[0] as HTMLElement);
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

// B6-table-navigation
describe("RunTabs top bar and sort", () => {
  it("AC-1, AC-2: both bars show the range and either › turns both", async () => {
    serve({ trades: SIXTY });
    show();
    const top = await screen.findByTestId("pager-top");
    const bottom = screen.getByTestId("pager-bottom");
    expect(within(top).getByText("1–50 of 60")).toBeTruthy();
    expect(within(top).getByText(/Times in UTC/)).toBeTruthy();
    expect(within(bottom).getByText("1–50 of 60")).toBeTruthy();
    await userEvent.click(within(top).getByRole("button", { name: "Next page" }));
    expect(await within(bottom).findByText("51–60 of 60")).toBeTruthy();
    expect(within(top).getByText("51–60 of 60")).toBeTruthy();
    await userEvent.click(within(bottom).getByRole("button", { name: "Previous page" }));
    expect(await within(top).findByText("1–50 of 60")).toBeTruthy();
    await userEvent.click(within(bottom).getByRole("button", { name: "Next page" }));
    expect(await within(top).findByText("51–60 of 60")).toBeTruthy();
  });

  it("AC-7, AC-8, AC-10: oldest first at open; the flip asks sort=desc&offset=0 and only that table flips", async () => {
    const fetch = serve({ trades: SIXTY });
    show();
    const head = await screen.findByRole("button", { name: "# ↑" });
    expect(head.closest("th")).toHaveAttribute("aria-sort", "ascending");
    expect(urls(fetch, "trades")[0]?.searchParams.get("sort")).toBe("asc");
    await userEvent.click(
      within(screen.getByTestId("pager-top")).getByRole("button", { name: "Next page" }),
    );
    await screen.findAllByText("51–60 of 60");
    await userEvent.click(screen.getByRole("button", { name: "# ↑" }));
    const flipped = await screen.findByRole("button", { name: "# ↓" });
    expect(flipped.closest("th")).toHaveAttribute("aria-sort", "descending");
    // the flip shows sort=desc&offset=0, asked once at open by the preload (B6-one-paint AC-16)
    const desc = urls(fetch, "trades").filter((u) => u.searchParams.get("sort") === "desc");
    expect(desc.map((u) => u.searchParams.get("offset"))).toEqual(["0"]);
    await waitFor(() => expect(screen.getAllByRole("row")[1]).toHaveTextContent("60"));
    // the other tables keep order and page
    await userEvent.click(screen.getByRole("tab", { name: /Signals/ }));
    expect(await screen.findByText("No signals in this run.")).toBeTruthy();
    expect(lastOf(fetch, "signals")?.searchParams.get("sort")).toBe("asc");
    expect(lastOf(fetch, "signals")?.searchParams.get("offset")).toBe("0");
  });

  it("AC-11: page 2 newest first asks offset=50 and reads 51–60 of 60", async () => {
    const fetch = serve({ trades: SIXTY });
    show();
    await userEvent.click(await screen.findByRole("button", { name: "# ↑" }));
    await screen.findByRole("button", { name: "# ↓" });
    await userEvent.click(
      within(screen.getByTestId("pager-top")).getByRole("button", { name: "Next page" }),
    );
    expect(await screen.findAllByText("51–60 of 60")).toHaveLength(2);
    const last = lastOf(fetch, "trades");
    expect(last?.searchParams.get("sort")).toBe("desc");
    expect(last?.searchParams.get("offset")).toBe("50");
    expect(screen.getByText("10")).toBeTruthy(); // trade 10 is the last row of desc page 2
  });

  it("AC-12: a highlighted row stays highlighted after a flip, on whatever page shows it", async () => {
    serve({ trades: SIXTY });
    show({ selected: "trade:1" });
    const row = (await screen.findByText("1", { selector: "td" })).closest("tr");
    expect(row).toHaveAttribute("aria-current", "true");
    await userEvent.click(screen.getByRole("button", { name: "# ↑" }));
    await screen.findByRole("button", { name: "# ↓" });
    // desc page 1 holds trades 60…11: trade 1 is not on it, so no row is highlighted
    await waitFor(() => expect(screen.getAllByRole("row")[1]).toHaveTextContent("60"));
    expect(document.querySelector("[aria-current]")).toBeNull();
    await userEvent.click(
      within(screen.getByTestId("pager-top")).getByRole("button", { name: "Next page" }),
    );
    await screen.findAllByText("51–60 of 60");
    const again = (await screen.findByText("1", { selector: "td" })).closest("tr");
    expect(again).toHaveAttribute("aria-current", "true");
  });

  it("AC-12: the highlight survives the flip on a single page", async () => {
    serve({ trades: { trades: [trade(1), trade(2)], total: 2 } });
    show({ selected: "trade:2" });
    await screen.findByText("1", { selector: "td" });
    await userEvent.click(screen.getByRole("button", { name: "# ↑" }));
    await screen.findByRole("button", { name: "# ↓" });
    expect(document.querySelector("[aria-current]")).toHaveTextContent("2");
  });

  it("7.3: Enter on the sort button flips the table", async () => {
    serve({ trades: SIXTY });
    show();
    const button = await screen.findByRole("button", { name: "# ↑" });
    button.focus();
    await userEvent.keyboard("{Enter}");
    expect(await screen.findByRole("button", { name: "# ↓" })).toBeTruthy();
  });

  it("AC-8, AC-10: Orders flip through the Order ID header", async () => {
    const fetch = serve({ orders: SEVENTY_ORDERS });
    show();
    await userEvent.click(await screen.findByRole("tab", { name: /Orders/ }));
    const panel = await screen.findByRole("tabpanel");
    const head = await within(panel).findByRole("button", { name: "Order ID ↑" });
    expect(head.closest("th")).toHaveAttribute("aria-sort", "ascending");
    expect(within(panel).getByRole("cell", { name: "1001" })).toBeTruthy();
    await userEvent.click(head);
    const flipped = await within(panel).findByRole("button", { name: "Order ID ↓" });
    expect(flipped.closest("th")).toHaveAttribute("aria-sort", "descending");
    const last = lastOf(fetch, "orders");
    expect(last?.searchParams.get("sort")).toBe("desc");
    expect(last?.searchParams.get("offset")).toBe("0");
    await waitFor(() => expect(within(panel).getAllByRole("row")[1]).toHaveTextContent("1070"));
    expect(within(panel).getAllByText("1–50 of 70")).toHaveLength(2);
  });

  it("AC-8, AC-10: Signals flip through the # header", async () => {
    const fetch = serve({ signals: SEVENTY_SIGNALS });
    show();
    await userEvent.click(await screen.findByRole("tab", { name: /Signals/ }));
    const panel = await screen.findByRole("tabpanel");
    const head = await within(panel).findByRole("button", { name: "# ↑" });
    expect(head.closest("th")).toHaveAttribute("aria-sort", "ascending");
    await userEvent.click(head);
    const flipped = await within(panel).findByRole("button", { name: "# ↓" });
    expect(flipped.closest("th")).toHaveAttribute("aria-sort", "descending");
    const last = lastOf(fetch, "signals");
    expect(last?.searchParams.get("sort")).toBe("desc");
    expect(last?.searchParams.get("offset")).toBe("0");
    await waitFor(() => expect(within(panel).getAllByRole("row")[1]).toHaveTextContent("70"));
  });

  it("AC-10: a flip leaves the other tables' order and page as they were", async () => {
    const fetch = serve({ trades: SIXTY, orders: SEVENTY_ORDERS, signals: SEVENTY_SIGNALS });
    show();
    // Trades newest first on page 2
    await userEvent.click(await screen.findByRole("button", { name: "# ↑" }));
    await screen.findByRole("button", { name: "# ↓" });
    await userEvent.click(
      within(screen.getByTestId("pager-top")).getByRole("button", { name: "Next page" }),
    );
    await screen.findAllByText("51–60 of 60");
    // Orders oldest first on page 2
    await userEvent.click(screen.getByRole("tab", { name: /Orders/ }));
    await screen.findByRole("button", { name: "Order ID ↑" });
    await userEvent.click(
      within(screen.getByTestId("pager-top")).getByRole("button", { name: "Next page" }),
    );
    await screen.findAllByText("51–70 of 70");
    // flip Signals
    await userEvent.click(screen.getByRole("tab", { name: /Signals/ }));
    await userEvent.click(await screen.findByRole("button", { name: "# ↑" }));
    await screen.findByRole("button", { name: "# ↓" });
    expect(lastOf(fetch, "signals")?.searchParams.get("sort")).toBe("desc");
    // Orders and Trades are as they were
    await userEvent.click(screen.getByRole("tab", { name: /Orders/ }));
    expect(await screen.findByRole("button", { name: "Order ID ↑" })).toBeTruthy();
    expect(screen.getAllByText("51–70 of 70")).toHaveLength(2);
    expect(lastOf(fetch, "orders")?.searchParams.get("sort")).toBe("asc");
    expect(lastOf(fetch, "orders")?.searchParams.get("offset")).toBe("50");
    await userEvent.click(screen.getByRole("tab", { name: /Trades/ }));
    expect(await screen.findByRole("button", { name: "# ↓" })).toBeTruthy();
    expect(screen.getAllByText("51–60 of 60")).toHaveLength(2);
    expect(lastOf(fetch, "trades")?.searchParams.get("sort")).toBe("desc");
    expect(lastOf(fetch, "trades")?.searchParams.get("offset")).toBe("50");
  });

  it("6.2: empty Orders have no Order ID button", async () => {
    const fetch = serve({});
    show();
    await userEvent.click(await screen.findByRole("tab", { name: /Orders/ }));
    await screen.findByText("No orders in this run.");
    // an empty table has no sort button (6.2); the request still carries the default order
    expect(lastOf(fetch, "orders")?.searchParams.get("sort")).toBe("asc");
    expect(screen.queryByRole("button", { name: /Order ID/ })).toBeNull();
  });

  it("6.9: while the new order loads the old order's page is not shown", async () => {
    let release: (() => void) | undefined;
    serve({
      trades: (url: URL) =>
        url.searchParams.get("sort") === "desc"
          ? new Promise((resolve) => {
              release = () => resolve(SIXTY(url));
            })
          : SIXTY(url),
    });
    show();
    await userEvent.click(await screen.findByRole("button", { name: "# ↑" }));
    // placeholder rows under both bars while it loads (B6-one-paint AC-18)
    expect(await screen.findAllByTestId("row-placeholder")).toHaveLength(50);
    expect(screen.getAllByText("1–50 of 60")).toHaveLength(2);
    expect(screen.queryByText("2023-03-13 03:00")).toBeNull();
    release?.();
    expect(await screen.findByRole("button", { name: "# ↓" })).toBeTruthy();
    await waitFor(() => expect(screen.getAllByRole("row")[1]).toHaveTextContent("60"));
  });

  it("6.1: 50 rows or fewer show both bars with disabled arrows", async () => {
    serve({ trades: { trades: [trade(1), trade(2)], total: 2 } });
    show();
    const top = await screen.findByTestId("pager-top");
    expect(within(top).getByText("1–2 of 2")).toBeTruthy();
    expect(within(top).getByRole("button", { name: "Next page" })).toBeDisabled();
    expect(within(top).getByRole("button", { name: "Previous page" })).toBeDisabled();
    expect(within(screen.getByTestId("pager-bottom")).getByText("1–2 of 2")).toBeTruthy();
  });

  it("6.2: no rows, no bars and no sort button", async () => {
    serve({});
    show();
    await screen.findByText("No trades in this run.");
    expect(screen.queryByTestId("pager-top")).toBeNull();
    expect(screen.queryByTestId("pager-bottom")).toBeNull();
    expect(screen.queryByRole("button", { name: /#/ })).toBeNull();
  });

  it("AC-9, AC-10: narrow shows the text button in the top bar, with no header button", async () => {
    narrowScreen();
    const fetch = serve({ trades: SIXTY });
    show();
    const top = await screen.findByTestId("pager-top");
    const button = within(top).getByRole("button", { name: "↑ Oldest first" });
    expect(screen.queryByRole("columnheader")).toBeNull();
    await userEvent.click(button);
    expect(await screen.findByRole("button", { name: "↓ Newest first" })).toBeTruthy();
    expect(lastOf(fetch, "trades")?.searchParams.get("sort")).toBe("desc");
    expect(lastOf(fetch, "trades")?.searchParams.get("offset")).toBe("0");
  });

  it("AC-13: the words come from the Russian dictionary", async () => {
    narrowScreen();
    window.history.pushState({}, "", "/?lang=ru");
    serve({ trades: SIXTY });
    show();
    const top = await screen.findByTestId("pager-top");
    const button = within(top).getByRole("button", { name: "↑ Сначала старые" });
    await userEvent.click(button);
    expect(await screen.findByRole("button", { name: "↓ Сначала новые" })).toBeTruthy();
    window.history.pushState({}, "", "/");
  });
});

// B1-independent-positions AC-33
describe("RunTabs Position and Tag columns", () => {
  const heads = () => screen.getAllByRole("columnheader").map((h) => h.textContent);

  it("ip_ac33_ trades show Position and Tag after the reason, tags as plain text", async () => {
    serve({
      trades: {
        trades: [
          trade(1, { position_id: 4, tag: "<b>scale-in</b>" }),
          trade(2, { position_id: 5, tag: null }),
        ],
        total: 2,
      },
    });
    show();
    await screen.findByText("<b>scale-in</b>");
    expect(heads().slice(-3)).toEqual(["Exit reason", "Position", "Tag"]);
    expect(document.querySelector("b")).toBeNull();
    const rows = screen.getAllByRole("row");
    expect(rows[2]?.textContent).toMatch(/5—$/);
  });

  it("ip_ac33_ trades without a position ID or tag show no such columns", async () => {
    serve({ trades: { trades: [trade(1)], total: 1 } });
    show();
    await screen.findByText("Take profit");
    expect(heads()).not.toContain("Position");
    expect(heads()).not.toContain("Tag");
  });

  it("ip_ac33_ orders show Position and Tag after the reason where a row has one", async () => {
    const col = (v: unknown) => [v];
    serve({
      orders: {
        orders: {
          order_id: col(7),
          time: col(1678676400),
          event: col("filled"),
          type: col("buy"),
          side: col("buy"),
          volume: col(1),
          price: col(1.06644),
          sl: col(null),
          tp: col(null),
          expires: col(null),
          oco: col(null),
          fill_price: col(1.06644),
          reason: col(null),
          position_id: col(3),
          tag: col("grid-2"),
        },
        total: 1,
      },
    });
    show();
    await userEvent.click(await screen.findByRole("tab", { name: /Orders/ }));
    await screen.findByText("grid-2");
    expect(heads().slice(-3)).toEqual(["Reason", "Position", "Tag"]);
  });
});
