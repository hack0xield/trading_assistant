import { focusManager, QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { createMemoryRouter, RouterProvider } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import { I18nProvider } from "@/lib/i18n";
import { routes } from "@/routes";

const sym = (symbol: string, over = {}) => ({
  symbol,
  cached_from: "2015-01",
  cached_to: "2026-11",
  months: 143,
  history_from: "2015-01-02",
  gaps: 12,
  longest_gap: { start: "2022-03-08T10:15:00Z", end: "2022-03-08T12:20:00Z", minutes: 125 },
  closed_weekdays: 1041,
  outliers: 2,
  ...over,
});

const PRICES = {
  profiles: ["metaquotes-demo"],
  profile: "metaquotes-demo",
  profile_file: true,
  calendar: { version: 7, last_day: "2026-11-30" },
  symbols: [
    sym("EURUSD"),
    sym("GBPUSD", {
      gaps: 0,
      months: 74,
      closed_weekdays: 0,
      outliers: 0,
      longest_gap: null,
    }),
    sym("USDJPY", {
      cached_from: null,
      cached_to: null,
      months: 0,
      gaps: null,
      longest_gap: null,
      closed_weekdays: null,
      outliers: null,
    }),
  ],
};

type Handler = (url: URL) => Response | Promise<Response>;

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });

function serve(prices: Handler) {
  const urls: URL[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn((request: Request) => {
      const url = new URL(request.url);
      const p = url.pathname;
      // The symbol panel and the datasets section ask too; these tests look at the price table only.
      if (p === "/api/v1/data/datasets") return json({ datasets: [] });
      if (p === "/api/v1/access") return json({}, 404); // the top bar asks on every page
      if (p.endsWith("/gaps")) return json({ gaps: [], total: 0 });
      if (p.endsWith("/outliers")) return json({ outliers: [], total: 0 });
      if (p.startsWith("/api/v1/data/prices/")) return json({ months: [], closed_weekdays: null });
      urls.push(url);
      return p === "/api/v1/data/prices" ? prices(url) : json({}, 404);
    }),
  );
  return urls;
}

function open(path = "/data") {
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

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  localStorage.clear();
});

const strip = /^No (trading calendar|broker profile file) for/;

// B2-data-view AC-15, AC-16, AC-17, AC-18, AC-22, AC-23
describe("Data page price table", () => {
  it("opens from the top bar after Runs and lists a row per symbol with the AC-16 columns", async () => {
    serve(() => json(PRICES));
    open("/strategies");
    const links = within(screen.getByRole("banner")).getAllByRole("link");
    expect(links.map((l) => l.textContent)).toEqual(["Runs", "Data"]);
    await userEvent.click(links[1] as HTMLElement);
    expect(await screen.findByRole("heading", { name: "Data", level: 1 })).toBeInTheDocument();
    for (const h of [
      "Symbol",
      "Cached from",
      "Cached to",
      "Months",
      "History from",
      "Gaps",
      "Longest gap",
      "Closed weekdays",
      "Outlier bars",
      "Calendar",
    ]) {
      expect(await screen.findByRole("columnheader", { name: h })).toBeInTheDocument();
    }
    expect(
      screen.getByText(/^Broker profile metaquotes-demo · view only · times in /),
    ).toBeVisible();
    const eur = screen.getByText("EURUSD").closest("tr") as HTMLElement;
    for (const text of [
      "2015-01",
      "2026-11",
      "143",
      "2015-01-02",
      "⚠ 12",
      "2 h 05 m",
      "1,041",
      "v7",
    ])
      expect(within(eur).getByText(text)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Details/ })).not.toBeInTheDocument();
    const gbp = screen.getByText("GBPUSD").closest("tr") as HTMLElement;
    expect(within(gbp).queryByText(/⚠/)).not.toBeInTheDocument();
  });

  it("says what is cached and how gaps are checked, and that the page is view only", async () => {
    serve(() => json(PRICES));
    open();
    expect(
      await screen.findByText(/^Only M1 is cached; every timeframe is built from it/),
    ).toBeVisible();
    expect(
      screen.getByText(
        "Gaps: 30 min or more with no M1 bar on a day the calendar marks open, outside its daily break. Closed weekdays are holidays, counted apart and never gaps. Checked against trading_calendar v7, which covers to 2026-11-30.",
      ),
    ).toBeVisible();
    const footer = screen.getByRole("contentinfo");
    expect(footer).toHaveTextContent(
      "View only. Data changes from the CLI: bt data import, bt data snapshot-specs, bt data infer-calendar and bt data refetch.",
    );
    expect(within(footer).queryByRole("button")).not.toBeInTheDocument();
  });

  it("shows `not cached` and dashes for a symbol with no month", async () => {
    serve(() => json(PRICES));
    open();
    const row = (await screen.findByText("USDJPY")).closest("tr") as HTMLElement;
    expect(within(row).getByText("not cached")).toBeInTheDocument();
    expect(within(row).getByText("0")).toBeInTheDocument();
    expect(within(row).getAllByText("—")).toHaveLength(5);
  });

  it("selects a symbol by a click on its row, or Enter or Space on it", async () => {
    serve(() => json(PRICES));
    open();
    const gbp = (await screen.findByText("GBPUSD")).closest("tr") as HTMLElement;
    await userEvent.click(within(gbp).getByText("GBPUSD"));
    expect(gbp).toHaveAttribute("aria-current", "true");
    const eur = screen.getByText("EURUSD").closest("tr") as HTMLElement;
    eur.focus();
    await userEvent.keyboard("{Enter}");
    expect(eur).toHaveAttribute("aria-current", "true");
    expect(gbp).not.toHaveAttribute("aria-current");
    gbp.focus();
    await userEvent.keyboard(" ");
    expect(gbp).toHaveAttribute("aria-current", "true");
  });
});

// B2-data-view AC-1, AC-16
describe("Data page profiles", () => {
  it("shows a profile select for more than one profile and asks for the chosen one in the URL", async () => {
    const urls = serve((url) =>
      json({
        ...PRICES,
        profiles: ["a-demo", "metaquotes-demo"],
        profile: url.searchParams.get("profile") ?? "a-demo",
      }),
    );
    const router = open("/data");
    const select = await screen.findByRole("combobox", { name: "Broker profile" });
    expect(urls[0]?.searchParams.get("profile")).toBeNull();
    await userEvent.selectOptions(select, "metaquotes-demo");
    expect(router.state.location.search).toBe("?profile=metaquotes-demo");
    await waitFor(() => expect(urls.at(-1)?.searchParams.get("profile")).toBe("metaquotes-demo"));
    expect(await screen.findByText(/Broker profile metaquotes-demo/)).toBeVisible();
  });

  it("shows no select for one profile", async () => {
    serve(() => json(PRICES));
    open();
    await screen.findByText("EURUSD");
    expect(screen.queryByRole("combobox")).not.toBeInTheDocument();
  });
});

// B2-data-view AC-24, AC-33, AC-25
describe("Data page warnings and empty state", () => {
  it("AC-24: a profile file but no calendar gives the calendar strip and dashes", async () => {
    serve(() => json({ ...PRICES, calendar: null }));
    open();
    expect(
      await screen.findByText(
        "No trading calendar for metaquotes-demo: gaps can't be checked. Run bt data infer-calendar.",
      ),
    ).toBeVisible();
    const row = screen.getByText("EURUSD").closest("tr") as HTMLElement;
    expect(within(row).queryByText(/⚠/)).not.toBeInTheDocument();
    expect(within(row).getAllByText("—").length).toBeGreaterThanOrEqual(5);
    expect(screen.queryByText(/Checked against trading_calendar/)).not.toBeInTheDocument();
  });

  it("AC-33: no profile file gives only the profile strip", async () => {
    serve(() => json({ ...PRICES, profile_file: false, calendar: null }));
    open();
    expect(
      await screen.findByText("No broker profile file for metaquotes-demo: gaps can't be checked."),
    ).toBeVisible();
    expect(screen.getAllByText(strip)).toHaveLength(1);
  });

  it("shows no strip when the calendar is there", async () => {
    serve(() => json(PRICES));
    open();
    await screen.findByText("EURUSD");
    expect(screen.queryByText(strip)).not.toBeInTheDocument();
  });

  it("AC-25: no profile shows the empty text", async () => {
    serve(() =>
      json({ profiles: [], profile: null, profile_file: false, calendar: null, symbols: [] }),
    );
    open();
    expect(await screen.findByText("No price data yet")).toBeVisible();
    expect(
      screen.getByText("bt run fetches the months a run needs; bt data refetch fetches more."),
    ).toBeVisible();
    expect(screen.queryByRole("table")).not.toBeInTheDocument();
    expect(screen.queryByText(strip)).not.toBeInTheDocument();
  });
});

// B2-data-view AC-27, AC-28
describe("Data page states", () => {
  it("AC-28: skeletons while the request is pending", async () => {
    serve(() => new Promise<Response>(() => {}));
    open();
    expect(await screen.findByRole("status", { name: "Loading" })).toHaveAttribute(
      "aria-busy",
      "true",
    );
    expect(screen.queryByRole("table")).not.toBeInTheDocument();
  });

  it("AC-27: an error strip with the status and Retry, then the table after Retry", async () => {
    let fail = true;
    const urls = serve(() => (fail ? json({ detail: "boom" }, 500) : json(PRICES)));
    open();
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Could not load price data: 500");
    expect(screen.getByText("View only.", { exact: false })).toBeVisible();
    fail = false;
    await userEvent.click(within(alert).getByRole("button", { name: "Retry" }));
    expect(await screen.findByText("EURUSD")).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(urls.length).toBe(2);
  });

  it("6.8: the open page keeps what it read when the window regains focus", async () => {
    serve(() => json(PRICES));
    open();
    expect(await screen.findByText("GBPUSD")).toBeInTheDocument();
    const settle = () => act(() => new Promise((r) => setTimeout(r, 50)));
    await settle();
    const calls = vi.mocked(fetch).mock.calls.length;
    try {
      act(() => {
        focusManager.setFocused(false);
        focusManager.setFocused(true);
      });
      await settle();
      expect(vi.mocked(fetch).mock.calls.length).toBe(calls);
    } finally {
      focusManager.setFocused(undefined);
    }
  });

  it("AC-27: no answer is told as such", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn((request: Request) =>
        new URL(request.url).pathname === "/api/v1/data/datasets"
          ? json({ datasets: [] })
          : Promise.reject(new TypeError("offline")),
      ),
    );
    open();
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Could not load price data: no answer",
    );
  });
});

// B2-data-view AC-30
describe("Data page in Russian", () => {
  it("shows every label, note, strip and empty text in Russian, commands and names unchanged", async () => {
    localStorage.setItem("bt.lang", "ru");
    serve(() => json({ ...PRICES, calendar: null }));
    open();
    expect(await screen.findByRole("heading", { name: "Данные", level: 1 })).toBeVisible();
    expect(screen.getByRole("link", { name: "Данные" })).toBeVisible();
    for (const h of ["Символ", "В кэше с", "Месяцев", "Пропуски", "Календарь"])
      expect(await screen.findByRole("columnheader", { name: h })).toBeInTheDocument();
    expect(screen.getByText(/^Профиль брокера metaquotes-demo · только просмотр/)).toBeVisible();
    expect(screen.getByText(/Нет торгового календаря для metaquotes-demo/)).toHaveTextContent(
      "Выполните bt data infer-calendar.",
    );
    expect(screen.getByRole("contentinfo")).toHaveTextContent(
      "Только просмотр. Данные меняются из CLI: bt data import, bt data snapshot-specs, bt data infer-calendar и bt data refetch.",
    );
    expect(screen.getByText("USDJPY")).toBeInTheDocument();
  });

  it("shows the empty and the not-cached texts in Russian", async () => {
    localStorage.setItem("bt.lang", "ru");
    serve(() => json({ ...PRICES, symbols: [PRICES.symbols[2]] }));
    open();
    expect(await screen.findByText("нет в кэше")).toBeInTheDocument();
  });

  it("shows the empty answer in Russian", async () => {
    localStorage.setItem("bt.lang", "ru");
    serve(() =>
      json({ profiles: [], profile: null, profile_file: false, calendar: null, symbols: [] }),
    );
    open();
    expect(await screen.findByText("Ценовых данных пока нет")).toBeVisible();
  });
});
