import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { Breakdown, Run } from "@/api/queries";
import { I18nProvider } from "@/lib/i18n";
import { BreakdownTab } from "./BreakdownTab";
import { RunTabs } from "./RunTabs";

const RUN_ID = "01JFZ8M3QK7T2V9C4XWB6N5RDX";

const fig = (trades: number, wins: number, net: number, pf: number | null = null) => ({
  trades,
  wins,
  win_rate: trades ? wins / trades : null,
  net_usd: net,
  profit_factor: pf,
});

const DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"] as const;

const answer = (over: Partial<Breakdown> = {}, weekend = false): Breakdown => ({
  run_id: RUN_ID,
  time_zone: { zone: "Europe/Athens", shift_hours: 0 },
  trades: 4,
  by_session: [
    { session: "asia", ...fig(1, 1, 12.5) },
    { session: "london", ...fig(2, 1, -30.25, 0.41) },
    { session: "new_york", ...fig(1, 0, 0) },
    { session: "outside", ...fig(0, 0, 0) },
  ],
  by_direction: [
    { direction: "long", ...fig(3, 1, 20.5, 1.234) },
    { direction: "short", ...fig(1, 0, -5) },
  ],
  by_weekday: DAYS.map((weekday, i) => ({
    weekday,
    ...(i === 0 ? fig(4, 1, 15.5, 2) : i === 5 && weekend ? fig(1, 1, 3) : fig(0, 0, 0)),
  })),
  by_hour: Array.from({ length: 24 }, (_, hour) => ({
    hour,
    ...(hour === 9 ? fig(4, 1, 15.5, 2) : fig(0, 0, 0)),
  })),
  ...over,
});

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });

afterEach(() => vi.unstubAllGlobals());

function show(respond: () => Response | Promise<Response>) {
  const fetch = vi.fn(respond);
  vi.stubGlobal("fetch", fetch);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <I18nProvider>
      <QueryClientProvider client={client}>
        <BreakdownTab runId={RUN_ID} />
      </QueryClientProvider>
    </I18nProvider>,
  );
  return { fetch, client };
}

describe("Breakdown tab", () => {
  it("AC-14: the tab sits right after Log, for a backtest, a live and a signal run", () => {
    for (const mode of ["backtest", "live", "signal"]) {
      vi.stubGlobal(
        "fetch",
        vi.fn(() => json({ trades: [], total: 0 })),
      );
      const run = {
        record: { mode, instrument: { symbol: "EURUSD", digits: 5 } },
      } as unknown as Run;
      const view = render(
        <I18nProvider>
          <QueryClientProvider client={new QueryClient()}>
            <RunTabs runId={RUN_ID} run={run} zone="UTC" tab="trades" onOpenTab={vi.fn()} />
          </QueryClientProvider>
        </I18nProvider>,
      );
      const names = screen.getAllByRole("tab").map((x) => x.textContent?.replace(/[\d,⚠✕ ]+$/, ""));
      expect(names[names.indexOf("Log") + 1]).toBe("Breakdown");
      view.unmount();
    }
  });

  it("AC-15: four tables in order, with the five columns", async () => {
    show(() => json(answer()));
    const tables = await screen.findAllByRole("table");
    expect(tables.map((x) => x.getAttribute("aria-label"))).toEqual([
      "By session",
      "By direction",
      "By weekday",
      "By hour",
    ]);
    const head = within(tables[0] as HTMLElement)
      .getAllByRole("columnheader")
      .map((x) => x.textContent);
    expect(head).toEqual(["Session", "Trades", "Win rate", "Net P&L (USD)", "Profit factor"]);
    const sessions = within(tables[0] as HTMLElement)
      .getAllByRole("row")
      .slice(1);
    expect(sessions.map((r) => within(r).getAllByRole("cell")[0]?.textContent)).toEqual([
      "Asia",
      "London",
      "New York",
      "Outside sessions",
    ]);
    const sides = within(tables[1] as HTMLElement)
      .getAllByRole("row")
      .slice(1);
    expect(within(sides[0] as HTMLElement).getAllByRole("cell")[0]?.textContent).toBe("▲ Long");
  });

  it("AC-16: win rate with 1 decimal, signed net with its colour, profit factor with 2, dash for null", async () => {
    show(() => json(answer()));
    const cellsOf = async (table: string, row: number) =>
      Array.from((await screen.findByRole("table", { name: table })).querySelectorAll("tbody tr"))[
        row
      ]?.querySelectorAll("td") ?? [];
    const london = Array.from(await cellsOf("By session", 1));
    expect(london.map((c) => c.textContent)).toEqual(["London", "2", "50.0%", "−30.25", "0.41"]);
    expect(london[3]?.className).toContain("text-loss");
    const asia = Array.from(await cellsOf("By session", 0));
    expect(asia[3]?.className).toContain("text-profit");
    expect(asia[4]?.textContent).toBe("—");
    const none = Array.from(await cellsOf("By session", 3));
    expect(none[2]?.textContent).toBe("—");
    const long = Array.from(await cellsOf("By direction", 0));
    expect(long[4]?.textContent).toBe("1.23");
  });

  it("AC-17: 24 hours, Monday to Friday, weekend days only with a trade", async () => {
    const view = show(() => json(answer()));
    const hours = await screen.findByRole("table", { name: "By hour" });
    const labels = Array.from(hours.querySelectorAll("tbody tr td:first-child")).map(
      (c) => c.textContent,
    );
    expect(labels).toHaveLength(24);
    expect(labels[0]).toBe("00:00");
    expect(labels[23]).toBe("23:00");
    const days = (name: string) =>
      Array.from(
        screen.getByRole("table", { name }).querySelectorAll("tbody tr td:first-child"),
      ).map((c) => c.textContent);
    expect(days("By weekday")).toEqual(["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]);
    view.client.setQueryData(["breakdown", RUN_ID], answer({}, true));
    await waitFor(() => expect(days("By weekday")).toContain("Saturday"));
    expect(days("By weekday")).not.toContain("Sunday");
  });

  it("AC-18: names the zone above the tables and the session hours under By session", async () => {
    show(() => json(answer({ time_zone: { zone: "Europe/Athens", shift_hours: 1 } })));
    expect(await screen.findByText(/Europe\/Athens \(broker server time, \+1 h\)/)).toBeTruthy();
    expect(screen.getByText(/Asia 09:00–18:00 Tokyo/)).toBeTruthy();
    expect(screen.getByText(/counts in both/)).toBeTruthy();
  });

  it("AC-19: a run with no trades shows the empty text and no tables", async () => {
    show(() => json(answer({ time_zone: null, trades: 0 })));
    expect(await screen.findByText("No trades in this run.")).toBeTruthy();
    expect(screen.queryByRole("table")).toBeNull();
  });

  it("AC-20: a failed request shows the reason, the status and Retry", async () => {
    let fail = true;
    const { fetch } = show(() =>
      fail ? json({ detail: "no broker profile x" }, 503) : json(answer()),
    );
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toContain("503");
    expect(alert.textContent).toContain("no broker profile x");
    fail = false;
    await userEvent.click(within(alert).getByRole("button", { name: "Retry" }));
    expect(await screen.findAllByRole("table")).toHaveLength(4);
    expect(fetch.mock.calls.length).toBeGreaterThanOrEqual(2);
  });

  it("AC-21: a stream update reloads the open breakdown", async () => {
    const { refreshTables } = await import("@/api/queries");
    let n = 0;
    const view = show(() => json(answer({ trades: ++n })));
    await screen.findAllByRole("table");
    refreshTables(view.client, RUN_ID);
    await waitFor(() => expect(n).toBe(2));
  });
});
