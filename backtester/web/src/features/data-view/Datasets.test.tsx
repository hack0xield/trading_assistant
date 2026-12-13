import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { createMemoryRouter, RouterProvider } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import { I18nProvider } from "@/lib/i18n";
import { routes } from "@/routes";

const SHA = "9f3c1e0a5b7d4c2e8a1f6b3d0c9e7a5b2d4f6a8c0e1b3d5f7a9c2e4b6d8f41d2";
const SHA_OLD = `5a2f9d13${"0".repeat(52)}e6b0`;

const DATASETS = {
  datasets: [
    {
      name: "cme_margins",
      kind: "effective-dated",
      scope: "global",
      description: "CME maintenance margin per contract in USD",
      latest: 2,
      rows: 1284,
      first_utc: "2010-01-04T00:00:00Z",
      last_utc: "2026-12-01T00:00:00Z",
      imported_utc: "2026-12-02T12:10:00Z",
      source: "stdin",
    },
    {
      name: "instrument_specs",
      kind: "effective-dated",
      scope: "demo",
      description: "Contract specs",
      latest: 1,
      rows: 12,
      first_utc: "2026-11-12T00:00:00Z",
      last_utc: "2026-12-05T00:00:00Z",
      imported_utc: "2026-12-05T09:00:00Z",
      source: "snapshot-specs",
    },
  ],
};

const version = (v: number, sha: string) => ({
  version: v,
  rows: 1200 + v,
  first_utc: "2010-01-04T00:00:00Z",
  last_utc: "2026-12-01T00:00:00Z",
  imported_utc: "2026-12-02T12:10:00Z",
  source: "stdin",
  rows_sha256: sha,
});

const NO_PRICES = { profiles: [], profile: null, profile_file: false, calendar: null, symbols: [] };

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });

function serve(datasets: unknown) {
  const urls: URL[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn((request: Request) => {
      const url = new URL(request.url);
      urls.push(url);
      const p = url.pathname;
      if (p === "/api/v1/data/prices") return json(NO_PRICES);
      if (p === "/api/v1/data/datasets") return json(datasets);
      if (p === "/api/v1/data/datasets/cme_margins/global")
        return json({ versions: [version(2, SHA), version(1, SHA_OLD)] });
      return json({}, 404);
    }),
  );
  return urls;
}

function open() {
  const router = createMemoryRouter(routes, { initialEntries: ["/data"] });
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

// B2-data-view AC-21, AC-26, AC-32
describe("Data page reference datasets", () => {
  it("lists the datasets with the AC-21 columns", async () => {
    serve(DATASETS);
    open();
    for (const h of [
      "Dataset",
      "Kind",
      "Scope",
      "Latest",
      "Rows",
      "From",
      "To",
      "Imported",
      "Source",
    ])
      expect(await screen.findByRole("columnheader", { name: h })).toBeInTheDocument();
    const row = screen.getByText("cme_margins").closest("tr") as HTMLElement;
    for (const text of ["global", "v2", "1,284", "2010-01-04", "2026-12-01", "stdin"])
      expect(within(row).getByText(text)).toBeInTheDocument();
  });

  it("shows From and To as days in the browser's zone (AC-23)", async () => {
    const resolved = Intl.DateTimeFormat.prototype.resolvedOptions;
    vi.spyOn(Intl.DateTimeFormat.prototype, "resolvedOptions").mockImplementation(function (
      this: Intl.DateTimeFormat,
    ) {
      return { ...resolved.call(this), timeZone: "Europe/Kyiv" };
    });
    // A broker day starts at 22:00 UTC the day before in Kyiv's winter offset (+02:00).
    const calendar = {
      ...DATASETS.datasets[0],
      name: "trading_calendar",
      scope: "metaquotes-demo",
      first_utc: "2015-01-01T22:00:00Z",
      last_utc: "2026-11-29T22:00:00Z",
      imported_utc: "2026-12-01T01:00:00Z",
    };
    serve({ datasets: [calendar] });
    open();
    const row = (await screen.findByText("trading_calendar")).closest("tr") as HTMLElement;
    for (const text of ["2015-01-02", "2026-11-30", "2026-12-01 03:00"])
      expect(within(row).getByText(text)).toBeInTheDocument();
    expect(within(row).queryByText("2026-11-29")).toBeNull();
  });

  it("says so when no dataset is stored", async () => {
    serve({ datasets: [] });
    open();
    expect(await screen.findByText("No reference datasets yet")).toBeVisible();
    expect(screen.getByText("Import one with bt data import.")).toBeVisible();
  });

  it("opens the versions of a dataset with the hash shortened, newest first", async () => {
    const urls = serve(DATASETS);
    open();
    const row = await screen.findByRole("row", { name: /^cme_margins .*global/ });
    expect(screen.queryByRole("button", { name: /Versions/ })).not.toBeInTheDocument();
    await userEvent.click(row);
    expect(row).toHaveAttribute("aria-current", "true");
    expect(await screen.findByText("cme_margins · versions, newest first")).toBeVisible();
    expect(screen.getByText("CME maintenance margin per contract in USD")).toBeVisible();
    expect(await screen.findByText("v2 · latest")).toBeVisible();
    expect(screen.getByText("9f3c1e0a…41d2")).toBeVisible();
    expect(screen.getByText("5a2f9d13…e6b0")).toBeVisible();
    expect(urls.some((u) => u.pathname === "/api/v1/data/datasets/cme_margins/global")).toBe(true);
    expect(screen.getByRole("columnheader", { name: "Rows SHA-256" })).toBeVisible();
  });

  it("opens a dataset's versions from the keyboard (Enter, Space) and keeps them on a second click", async () => {
    const urls = serve(DATASETS);
    open();
    const row = await screen.findByRole("row", { name: /^cme_margins .*global/ });
    row.focus();
    await userEvent.keyboard("{Enter}");
    expect(await screen.findByText("cme_margins · versions, newest first")).toBeVisible();
    await userEvent.keyboard(" ");
    await userEvent.click(row);
    expect(screen.getByText("cme_margins · versions, newest first")).toBeVisible();
    expect(row).toHaveAttribute("aria-current", "true");
    expect(urls.filter((u) => u.pathname.endsWith("/datasets/cme_margins/global")).length).toBe(1);
  });

  it("shows an error strip for the datasets and keeps the rest", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn((request: Request) =>
        new URL(request.url).pathname === "/api/v1/data/prices" ? json(NO_PRICES) : json({}, 500),
      ),
    );
    open();
    expect(await screen.findByText("Could not load reference datasets: 500")).toBeVisible();
    expect(screen.getByText("No price data yet")).toBeVisible();
  });
});
