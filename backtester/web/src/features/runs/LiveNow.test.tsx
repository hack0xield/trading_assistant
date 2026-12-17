import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { createMemoryRouter, RouterProvider } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import { I18nProvider } from "@/lib/i18n";
import { routes } from "@/routes";

const json = (body: unknown) =>
  new Response(JSON.stringify(body), { headers: { "content-type": "application/json" } });

const live = (id: string, over = {}) => ({
  run_id: id,
  created_utc: "2026-12-14T08:00:00Z",
  type: "sample_ma_cross",
  strategy: "eurusd_h1",
  symbol: "EURUSD",
  timeframe: "H1",
  first_day: "2026-12-14",
  last_day: "2026-12-14",
  requester: "admin",
  trades: 3,
  net_usd: 120.5,
  link: null,
  mode: "live",
  status: "running",
  position: null,
  terminal_off_since: null,
  ...over,
});
const A = "01JFZ00000000000000000AAAA";
const B = "01JFZ00000000000000000BBBB";
const C = "01JFZ00000000000000000CCCC";

/** `running` is what the server answers Live now's request with, changed by a test between asks. */
function serve(state: { running: unknown[] }, writes = false, stops: unknown[] = []) {
  const urls: URL[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (request: Request) => {
      const url = new URL(request.url);
      if (url.pathname === "/api/v1/access") return json({ writes });
      if (request.method === "POST" && url.pathname.endsWith("/stop")) {
        stops.push({ path: url.pathname, body: await request.json() });
        return new Response(
          JSON.stringify({
            run_id: url.pathname.split("/")[4],
            stop_requested: "2026-12-14T11:00:00Z",
          }),
          { status: 202, headers: { "content-type": "application/json" } },
        );
      }
      urls.push(url);
      if (url.pathname === "/api/v1/strategies") return json({ types: [] });
      if (url.pathname === "/api/v1/jobs") return json({ jobs: [], total: 0 });
      if (url.searchParams.get("status") === "running")
        return json({ runs: state.running, total: state.running.length });
      return json({ runs: [], total: 0 });
    }),
  );
  return urls;
}

const open = () => {
  const router = createMemoryRouter(routes, { initialEntries: ["/strategies/sample_ma_cross"] });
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
};

afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
  localStorage.clear();
});

describe("Live now", () => {
  it("AC-21: lists running runs oldest start first with status, trades, net and open P&L", async () => {
    const urls = serve({
      running: [
        live(B, { created_utc: "2026-12-14T09:00:00Z", mode: "signal", trades: 0, net_usd: 0 }),
        live(A, {
          position: {
            side: "long",
            volume: 1,
            price: 1.07,
            floating_usd: -12.3,
            as_of: "2026-12-14T09:00:00Z",
          },
        }),
        live(C, {
          created_utc: "2026-12-14T10:00:00Z",
          terminal_off_since: "2026-12-14T10:30:00Z",
        }),
      ],
    });
    open();
    await screen.findByRole("heading", { name: /Live now/ });
    const q = urls.find((u) => u.searchParams.get("status") === "running")?.searchParams;
    expect(q?.get("type")).toBe("sample_ma_cross");
    const heads = screen.getAllByRole("columnheader").map((h) => h.textContent);
    expect(heads.slice(0, 9)).toEqual([
      "Status",
      "Kind",
      "Strategy",
      "Symbol · TF",
      "Started",
      "Requester",
      "Trades",
      "Net, USD",
      "Open P&L, USD",
    ]);
    const body = screen.getAllByRole("row").slice(1);
    const text = body.map((r) => r.textContent ?? "");
    expect(text).toHaveLength(3);
    // Oldest start first: A (08:00 local-zone-independent order), B, C.
    expect(text[0]).toContain("● Live");
    expect(text[0]).toContain("3 + 1 open");
    expect(text[0]).toContain("+120.50");
    expect(text[0]).toContain("−12.30");
    expect(text[1]).toContain("● Signal");
    expect(text[1]).toContain("signal");
    expect(text[1]).toContain("—");
    expect(text[2]).toContain("⚠ Terminal off");
    expect(text[2]).not.toContain("● Live");
  });

  it("AC-21: a row opens its run", async () => {
    serve({ running: [live(A)] });
    const router = open();
    await screen.findByRole("heading", { name: /Live now/ });
    await userEvent.click(screen.getByText("admin"));
    expect(router.state.location.pathname).toBe(`/runs/${A}`);
  });

  it("AC-22: asks again every 3 s, adds a run that starts and drops one that ends", async () => {
    const state = { running: [live(A)] as unknown[] };
    const urls = serve(state);
    vi.useFakeTimers({ shouldAdvanceTime: true });
    open();
    await screen.findByRole("heading", { name: /Live now/ });
    const asks = () => urls.filter((u) => u.searchParams.get("status") === "running").length;
    const before = asks();
    state.running = [live(A, { trades: 4, net_usd: 99 }), live(B, { mode: "signal" })];
    await act(() => vi.advanceTimersByTimeAsync(3100));
    await waitFor(() => expect(screen.getAllByRole("row")).toHaveLength(3));
    expect(asks()).toBeGreaterThan(before);
    expect(screen.getByText("+99.00")).toBeInTheDocument();
    state.running = [live(B, { mode: "signal" })];
    await act(() => vi.advanceTimersByTimeAsync(3100));
    await waitFor(() => expect(screen.getAllByRole("row")).toHaveLength(2));
    expect(screen.queryByText("+99.00")).toBeNull();
  });

  it("AC-22: asks no more while the tab is hidden", async () => {
    const urls = serve({ running: [live(A)] });
    vi.useFakeTimers({ shouldAdvanceTime: true });
    open();
    await screen.findByRole("heading", { name: /Live now/ });
    vi.spyOn(document, "visibilityState", "get").mockReturnValue("hidden");
    const asks = () => urls.filter((u) => u.searchParams.get("status") === "running").length;
    await act(() => vi.advanceTimersByTimeAsync(3100));
    const hidden = asks();
    await act(() => vi.advanceTimersByTimeAsync(10_000));
    expect(asks()).toBe(hidden);
    vi.restoreAllMocks();
  });

  it("AC-23: shows no table when nothing runs, and AC-22 shows it once a run starts", async () => {
    const state = { running: [] as unknown[] };
    serve(state);
    vi.useFakeTimers({ shouldAdvanceTime: true });
    open();
    await act(() => vi.advanceTimersByTimeAsync(500));
    expect(screen.queryByText(/Live now/)).toBeNull();
    state.running = [live(A)];
    await act(() => vi.advanceTimersByTimeAsync(3100));
    await screen.findByRole("heading", { name: /Live now/ });
  });

  it("AC-25: shows its labels in Russian after the switch", async () => {
    serve({
      running: [
        live(A, {
          terminal_off_since: "2026-12-14T10:30:00Z",
          position: {
            side: "long",
            volume: 1,
            price: 1,
            floating_usd: 5,
            as_of: "2026-12-14T10:00:00Z",
          },
        }),
      ],
    });
    open();
    await screen.findByRole("heading", { name: /Live now/ });
    await userEvent.click(screen.getByRole("button", { name: "RU" }));
    const table = screen.getAllByRole("table")[0] as HTMLElement;
    expect(screen.getByRole("heading", { name: /Сейчас идут/ })).toBeInTheDocument();
    expect(within(table).getByText("⚠ Терминал выключен")).toBeInTheDocument();
    expect(within(table).getByText("3 + 1 открыта")).toBeInTheDocument();
    expect(within(table).getByRole("columnheader", { name: "Вид" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "EN" }));
  });
});

describe("Live now Stop…", () => {
  // Rows come oldest first: A, then B (the same start time keeps the order).
  const rowOf = (id: string) => screen.getAllByRole("row")[id === A ? 1 : 2] as HTMLElement;

  it("AC-26: each row with no stop request ends with Stop… where writes are allowed", async () => {
    serve({ running: [live(A), live(B, { mode: "signal" })] }, true);
    open();
    await screen.findByRole("heading", { name: /Live now/ });
    expect(await screen.findAllByRole("button", { name: "Stop…" })).toHaveLength(2);
  });

  it("AC-26: Stop… opens the dialog, not the run; Stop and close all sends one request for the row", async () => {
    const stops: unknown[] = [];
    serve({ running: [live(A)] }, true, stops);
    const router = open();
    await userEvent.click(await screen.findByRole("button", { name: "Stop…" }));
    expect(router.state.location.pathname).toBe("/strategies/sample_ma_cross");
    await userEvent.click(screen.getByRole("button", { name: "Stop and close all" }));
    await waitFor(() => expect(stops).toHaveLength(1));
    expect(stops[0]).toEqual({ path: `/api/v1/runs/${A}/stop`, body: { keep_positions: false } });
  });

  it("AC-33: a row with a stop request reads Stopping… and has no Stop…", async () => {
    serve(
      {
        running: [
          live(A, {
            stop_requested: "2026-12-14T11:00:00Z",
            terminal_off_since: "2026-12-14T10:30:00Z",
          }),
          live(B),
        ],
      },
      true,
    );
    open();
    await screen.findByRole("heading", { name: /Live now/ });
    expect(await screen.findAllByRole("button", { name: "Stop…" })).toHaveLength(1);
    expect(rowOf(A)).toHaveTextContent("◌ Stopping…");
    expect(rowOf(A)).not.toHaveTextContent("Terminal off");
    expect(rowOf(B)).toHaveTextContent("● Live");
  });

  it("AC-33: a 202 shows the row as Stopping… at once", async () => {
    serve({ running: [live(A)] }, true);
    open();
    await userEvent.click(await screen.findByRole("button", { name: "Stop…" }));
    await userEvent.click(screen.getByRole("button", { name: "Stop and close all" }));
    await waitFor(() => expect(rowOf(A)).toHaveTextContent("◌ Stopping…"));
    expect(screen.queryByRole("button", { name: "Stop…" })).toBeNull();
  });

  it("AC-43: no Stop… where writes are not allowed", async () => {
    serve({ running: [live(A)] }, false);
    open();
    await screen.findByRole("heading", { name: /Live now/ });
    await new Promise((r) => setTimeout(r, 30));
    expect(screen.queryByRole("button", { name: "Stop…" })).toBeNull();
  });

  it("ip_ac60_ a hedging row shows closed + <n> open and the summed open P&L", async () => {
    serve({
      running: [
        live(A, {
          open_positions: { count: 3, floating_usd: -45.2, as_of: "2026-12-14T09:00:00Z" },
        }),
        live(B, { open_positions: null }),
      ],
    });
    open();
    await screen.findByRole("heading", { name: /Live now/ });
    const text = screen
      .getAllByRole("row")
      .slice(1)
      .map((r) => r.textContent ?? "");
    expect(text[0]).toContain("3 + 3 open");
    expect(text[0]).toContain("−45.20");
    expect(text[1]).not.toContain("open");
    expect(text[1]).toContain("—");
  });
});
