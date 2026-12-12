import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { createMemoryRouter, RouterProvider } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import { I18nProvider } from "@/lib/i18n";
import { routes } from "@/routes";

const sym = (symbol: string, over = {}) => ({
  symbol,
  cached_from: "2026-09",
  cached_to: "2026-11",
  months: 3,
  history_from: "2026-09-02",
  gaps: 12,
  longest_gap: { start: "2026-10-08T10:15:00Z", end: "2026-10-08T12:20:00Z", minutes: 125 },
  closed_weekdays: 41,
  outliers: 2,
  ...over,
});

const PRICES = {
  profiles: ["demo"],
  profile: "demo",
  profile_file: true,
  calendar: { version: 7, last_day: "2026-11-30" },
  symbols: [
    sym("AUDUSD", { cached_from: null, cached_to: null, months: 0, gaps: null }),
    sym("EURUSD"),
    sym("GBPUSD", { gaps: 0, closed_weekdays: 0, outliers: 0 }),
  ],
};

const MONTHS = {
  months: [
    { month: "2026-08", status: "before_history", version: null, gaps: null },
    { month: "2026-09", status: "cached", version: 2, gaps: 0 },
    { month: "2026-10", status: "cached", version: 1, gaps: 3 },
    { month: "2026-11", status: "not_cached", version: null, gaps: null },
    { month: "2026-12", status: "current", version: null, gaps: null },
  ],
  closed_weekdays: ["2026-01-01", "2026-04-03", "2026-12-25"],
};

const gap = (i: number) => ({
  start: `2026-10-${String(i + 1).padStart(2, "0")}T10:00:00Z`,
  end: `2026-10-${String(i + 1).padStart(2, "0")}T10:40:00Z`,
  minutes: 40,
});

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });

function serve() {
  const urls: URL[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn((request: Request) => {
      const url = new URL(request.url);
      urls.push(url);
      const p = url.pathname;
      const off = Number(url.searchParams.get("offset") ?? 0);
      if (p === "/api/v1/data/prices") return json(PRICES);
      if (p === "/api/v1/data/datasets") return json({ datasets: [] });
      if (p.endsWith("/gaps"))
        return json({
          gaps: Array.from({ length: off === 0 ? 10 : 2 }, (_, i) => gap(i + off)),
          total: 12,
        });
      if (p.endsWith("/outliers"))
        return json({ outliers: [{ time: "2026-10-05T01:13:00Z", reason: "range" }], total: 1 });
      if (p.startsWith("/api/v1/data/prices/")) return json(MONTHS);
      return json({}, 404);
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
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  localStorage.clear();
});

// B2-data-view AC-19, AC-20
describe("Data page symbol panel", () => {
  it("opens on the first symbol with a cached month and shows its months, gaps and outliers", async () => {
    const urls = serve();
    open();
    expect(await screen.findByRole("heading", { name: /^EURUSD · M1 by month/ })).toBeVisible();
    expect(
      await screen.findByText(
        "3 months cached · 2026-09-02 to 2026-11-30 · 2026-12 is fetched per run",
      ),
    ).toBeVisible();
    expect(urls.some((u) => u.pathname === "/api/v1/data/prices/demo/AUDUSD")).toBe(false);
    expect(screen.getByRole("button", { name: "Details: EURUSD" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    const cell = await screen.findByRole("img", { name: "2026-10, Cached, gaps, 3 gaps, v1" });
    expect(cell).toHaveAttribute("title", "2026-10, Cached, gaps, 3 gaps, v1");
    expect(screen.getByRole("img", { name: "2026-09, Cached, no gaps, v2" })).toBeInTheDocument();
    expect(screen.getByRole("img", { name: "2026-11, At the broker, not cached" })).toBeVisible();
    expect(screen.getByRole("img", { name: "2026-12, Current month, never stored" })).toBeVisible();
    expect(screen.getByRole("img", { name: "2026-08, Before history" })).toBeInTheDocument();
    for (const l of ["Cached, no gaps", "Cached, gaps", "At the broker, not cached"])
      expect(screen.getAllByText(l).length).toBeGreaterThan(0);
    expect(await screen.findByText("kept as the broker sent them")).toBeVisible();
    expect(
      await screen.findByText(
        "41 closed weekdays from 2026-01 to 2026-12, e.g. 2026-04-03 and 2026-12-25. Not gaps.",
      ),
    ).toBeVisible();
  });

  it("pages the gaps 10 at a time through the endpoint", async () => {
    const urls = serve();
    open();
    expect(await screen.findByText("12 in all · longest first · 10 shown")).toBeVisible();
    await userEvent.click(screen.getByRole("button", { name: "Next page of gaps" }));
    expect(await screen.findByText("12 in all · longest first · 2 shown")).toBeVisible();
    const q = urls.filter((u) => u.pathname.endsWith("/gaps")).map((u) => u.search);
    expect(q).toContain("?limit=10&offset=10");
    expect(screen.getByRole("button", { name: "Next page of gaps" })).toBeDisabled();
  });

  it("switches to the symbol whose Details is pressed", async () => {
    serve();
    open();
    await screen.findByRole("heading", { name: /^EURUSD · M1 by month/ });
    const row = screen.getByText("GBPUSD").closest("tr") as HTMLElement;
    await userEvent.click(within(row).getByRole("button", { name: "Details: GBPUSD" }));
    expect(await screen.findByRole("heading", { name: /^GBPUSD · M1 by month/ })).toBeVisible();
  });

  it("shows the interface in Russian", async () => {
    serve();
    localStorage.setItem("bt.lang", "ru");
    open();
    expect(await screen.findByRole("heading", { name: /^EURUSD · M1 по месяцам/ })).toBeVisible();
    expect(await screen.findByText("Янв")).toBeVisible();
    expect(
      await screen.findByText(
        "Закрытых будних дней: 41, с 2026-01 по 2026-12, например 2026-04-03 и 2026-12-25. Не пропуски.",
      ),
    ).toBeVisible();
  });
});
