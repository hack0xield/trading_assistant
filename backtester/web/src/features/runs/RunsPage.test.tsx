import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { createMemoryRouter, RouterProvider } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import { I18nProvider } from "@/lib/i18n";
import { routes } from "@/routes";

const STRATEGIES = {
  types: [
    {
      type: "margin_zone_e50",
      version: 2,
      runs: 61,
      strategies: [
        { name: "eurusd_a", config: null, runs: 23, tier: "popular", saved: null },
        { name: "eurusd_b", config: null, runs: 6, tier: "rare", saved: null },
        { name: "eurusd_c_money", config: null, runs: 0, tier: "untested", saved: null },
      ],
    },
    {
      type: "sample_ma_cross",
      version: 1,
      runs: 9,
      strategies: [{ name: "eurusd_h1", config: null, runs: 8, tier: "rare", saved: null }],
    },
  ],
};

const row = (i: number, over = {}) => ({
  run_id: `01JFZ${String(i).padStart(21, "0")}`,
  created_utc: "2026-12-11T14:05:00Z",
  type: "margin_zone_e50",
  strategy: "eurusd_a",
  symbol: "EURUSD",
  timeframe: "H4",
  first_day: "2020-10-01",
  last_day: "2026-09-30",
  requester: "admin",
  trades: 42,
  net_usd: 4872.6,
  link: null,
  mode: "backtest",
  status: "done",
  ...over,
});

type Handler = (url: URL) => Response | Promise<Response>;

function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  });
}

/** Answers History's request with `runs`, and Live now's (`status=running`) with `live`, none by
 * default. The top bar's `GET /api/v1/access` is not counted (plan 1.7). */
function serve(
  runs: Handler,
  live: Handler = () => json({ runs: [], total: 0 }),
  strategies: () => unknown = () => STRATEGIES,
  writes = false,
) {
  const urls: URL[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn((request: Request) => {
      const url = new URL(request.url);
      if (url.pathname === "/api/v1/access") return json({ writes });
      urls.push(url);
      if (url.pathname === "/api/v1/strategies") return json(strategies());
      return url.searchParams.get("status") === "running" ? live(url) : runs(url);
    }),
  );
  return urls;
}

/** The query of History's request: the one that is not Live now's. */
const historyQuery = (urls: URL[]) =>
  urls.find((u) => u.pathname === "/api/v1/runs" && u.searchParams.get("status") !== "running")
    ?.searchParams;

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

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

// B2-run-viewer AC-23
describe("Runs page strategies list", () => {
  it("lists types with version and runs, tier badges, and marks the selected strategy", async () => {
    serve(() => json({ runs: [], total: 0 }));
    open("/strategies/margin_zone_e50/eurusd_b");
    expect(await screen.findByText("v2 · 61 runs")).toBeInTheDocument();
    expect(screen.getByText("v1 · 9 runs")).toBeInTheDocument();
    expect(screen.getByText("popular · 23")).toBeInTheDocument();
    expect(screen.getByText("rare · 6")).toBeInTheDocument();
    expect(screen.getByText("untested")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /eurusd_b/ })).toHaveAttribute("aria-current", "page");
    expect(screen.getByRole("link", { name: /eurusd_a/ })).not.toHaveAttribute("aria-current");
  });

  it("filters the list on type and strategy names", async () => {
    serve(() => json({ runs: [], total: 0 }));
    open("/strategies");
    await screen.findByText("v2 · 61 runs");
    await userEvent.type(screen.getByRole("searchbox"), "h1");
    expect(screen.queryByText("v2 · 61 runs")).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: /eurusd_h1/ })).toBeInTheDocument();
    await userEvent.clear(screen.getByRole("searchbox"));
    await userEvent.type(screen.getByRole("searchbox"), "margin");
    expect(screen.getByRole("link", { name: /eurusd_c_money/ })).toBeInTheDocument();
    expect(screen.queryByText("v1 · 9 runs")).not.toBeInTheDocument();
  });

  it("asks again on focus, so a finished backtest shows in the counts and tier badges", async () => {
    let types = STRATEGIES.types;
    const urls = serve(
      () => json({ runs: [], total: 0 }),
      undefined,
      () => ({ types }),
    );
    open("/strategies");
    await screen.findByText("v2 · 61 runs");
    const asked = () => urls.filter((u) => u.pathname === "/api/v1/strategies").length;
    const before = asked();
    types = [
      {
        ...STRATEGIES.types[0],
        runs: 62,
        strategies: [{ name: "eurusd_c_money", config: null, runs: 1, tier: "rare", saved: null }],
      },
    ] as typeof types;
    // TanStack Query listens for `visibilitychange` on `window`.
    await act(async () => {
      window.dispatchEvent(new Event("visibilitychange"));
    });
    expect(await screen.findByText("v2 · 62 runs")).toBeInTheDocument();
    expect(screen.getByText("rare · 1")).toBeInTheDocument();
    expect(asked()).toBe(before + 1);
  });
});

// B2-run-viewer AC-24
describe("Runs page history", () => {
  it("asks for the type and strategy of the path and shows the columns of the run", async () => {
    const urls = serve(() => json({ runs: [row(1, { net_usd: -188.4, trades: 5 })], total: 1 }));
    open("/strategies/margin_zone_e50/eurusd_a");
    const cell = await screen.findByRole("link", { name: row(1).run_id });
    expect(cell).toHaveAttribute("href", `/runs/${row(1).run_id}`);
    const query = historyQuery(urls);
    expect(query?.get("type")).toBe("margin_zone_e50");
    expect(query?.get("strategy")).toBe("eurusd_a");
    expect(query?.get("limit")).toBe("50");
    expect(query?.get("offset")).toBe("0");
    expect(query?.get("running")).toBe("false");
    const tr = cell.closest("tr") as HTMLElement;
    expect(within(tr).getByText("EURUSD H4")).toBeInTheDocument();
    expect(within(tr).getByText("2020-10-01 – 2026-09-30")).toBeInTheDocument();
    expect(within(tr).getByText("−188.40")).toBeInTheDocument();
    for (const h of [
      "Created",
      "Kind",
      "Status",
      "Strategy",
      "Symbol · TF",
      "Period",
      "Requester",
      "Trades",
      "Net, USD",
      "Run",
    ]) {
      expect(screen.getByRole("columnheader", { name: h })).toBeInTheDocument();
    }
  });

  it("asks for all runs on /strategies and the empty name on /-", async () => {
    const urls = serve(() => json({ runs: [], total: 0 }));
    open("/strategies");
    await screen.findByText("No runs yet");
    const all = historyQuery(urls);
    expect(all?.has("type")).toBe(false);
    expect(all?.has("strategy")).toBe(false);
  });

  it("sends strategy=- for the path /strategies/<type>/-", async () => {
    const urls = serve(() => json({ runs: [], total: 0 }));
    open("/strategies/margin_zone_e50/-");
    await screen.findByText("No runs yet");
    expect(historyQuery(urls)?.get("strategy")).toBe("-");
  });

  it("pages through offset", async () => {
    const urls = serve((url) => {
      const offset = Number(url.searchParams.get("offset"));
      return json({ runs: [row(offset + 1)], total: 120 });
    });
    open("/strategies");
    await screen.findByText(/1–1 of 120/);
    const previous = screen.getByRole("button", { name: "Previous page" });
    expect(previous).toBeDisabled();
    await userEvent.click(screen.getByRole("button", { name: "Next page" }));
    await waitFor(() => expect(screen.getByText(/51–51 of 120/)).toBeInTheDocument());
    expect(urls.some((u) => u.searchParams.get("offset") === "50")).toBe(true);
    await userEvent.click(screen.getByRole("button", { name: "Next page" }));
    await screen.findByText(/101–101 of 120/);
    expect(screen.getByRole("button", { name: "Next page" })).toBeDisabled();
  });
});

// B2-run-viewer AC-73, AC-74, AC-75
describe("Runs page history row", () => {
  const RUN = row(1).run_id;

  async function history() {
    serve(() => json({ runs: [row(1)], total: 1 }));
    const router = open("/strategies");
    const link = await screen.findByRole("link", { name: RUN });
    const windowOpen = vi.spyOn(window, "open").mockReturnValue(null);
    return { router, tr: link.closest("tr") as HTMLElement, link, open: windowOpen };
  }

  it("is a focusable pointer row with the surface-2 hover", async () => {
    const { tr } = await history();
    expect(tr).toHaveAttribute("tabindex", "0");
    expect(tr).toHaveClass("cursor-pointer", "hover:bg-surface-2");
  });

  it("opens the run in this tab on a click anywhere in it", async () => {
    const { router, tr, open } = await history();
    await userEvent.click(within(tr).getByText("admin"));
    expect(router.state.location.pathname).toBe(`/runs/${RUN}`);
    expect(open).not.toHaveBeenCalled();
  });

  it("opens the run in a new tab on a Ctrl, Cmd or middle click", async () => {
    const { router, tr, open } = await history();
    const user = userEvent.setup();
    const cell = within(tr).getByText("admin");
    for (const key of ["Control", "Meta"]) {
      await user.keyboard(`{${key}>}`);
      await user.click(cell);
      await user.keyboard(`{/${key}}`);
    }
    await user.pointer({ keys: "[MouseMiddle]", target: cell });
    expect(open.mock.calls).toEqual([
      [`/runs/${RUN}`, "_blank", "noopener"],
      [`/runs/${RUN}`, "_blank", "noopener"],
      [`/runs/${RUN}`, "_blank", "noopener"],
    ]);
    expect(router.state.location.pathname).toBe("/strategies");
  });

  it("opens the run on Enter when the row has focus", async () => {
    const { router, tr } = await history();
    tr.focus();
    await userEvent.keyboard("{Enter}");
    expect(router.state.location.pathname).toBe(`/runs/${RUN}`);
  });

  it("leaves a middle click on the Run link to the link", async () => {
    const { link, open } = await history();
    await userEvent.pointer({ keys: "[MouseMiddle]", target: link });
    expect(open).not.toHaveBeenCalled();
  });
});

// B2-run-viewer AC-25
describe("Runs page empty", () => {
  it("shows No runs yet and the hint", async () => {
    serve(() => json({ runs: [], total: 0 }));
    open("/strategies/sample_ma_cross");
    expect(await screen.findByText("No runs yet")).toBeInTheDocument();
    expect(screen.getByText("bt run prints a link to each new run.")).toBeInTheDocument();
    expect(screen.queryByRole("table")).not.toBeInTheDocument();
  });
});

// B2-run-viewer AC-41
describe("Runs page errors", () => {
  it("shows an error strip with the status and Retry that repeats the failed request", async () => {
    let fail = true;
    const urls = serve(() =>
      fail ? json({ detail: "run index unavailable" }, 503) : json({ runs: [row(1)], total: 1 }),
    );
    open("/strategies");
    expect(await screen.findByText("Could not load runs: 503")).toBeInTheDocument();
    expect(await screen.findByText("v2 · 61 runs")).toBeInTheDocument();
    fail = false;
    const before = urls.length;
    await userEvent.click(screen.getByRole("button", { name: "Retry" }));
    await screen.findByRole("link", { name: row(1).run_id });
    expect(urls.length).toBe(before + 1);
  });

  it("says no answer when the request fails", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(() => Promise.reject(new TypeError("down"))),
    );
    open("/strategies");
    expect(await screen.findByText("Could not load strategies: no answer")).toBeInTheDocument();
    expect(screen.getByText("Could not load runs: no answer")).toBeInTheDocument();
  });

  it("shows skeletons while loading", () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(() => new Promise(() => {})),
    );
    open("/strategies");
    expect(screen.getAllByLabelText("Loading").length).toBe(2);
  });
});

// B2-run-viewer AC-18, AC-19
describe("Runs page language", () => {
  it("translates its own texts and not API names or numbers after the switch", async () => {
    serve(() => json({ runs: [row(1)], total: 1 }));
    open("/strategies");
    await screen.findByText("v2 · 61 runs");
    await userEvent.click(screen.getByRole("button", { name: "RU" }));
    expect(screen.getByText("v2 · запусков: 61")).toBeInTheDocument();
    expect(screen.getByText("Типы стратегий")).toBeInTheDocument();
    expect(screen.getAllByText("eurusd_a").length).toBeGreaterThan(0);
    expect(screen.getByText("EURUSD H4")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "EN" }));
    localStorage.clear();
  });
});

describe("Runs page History of live runs", () => {
  it("AC-24: adds Kind and Status after Created, and asks for runs that are not running", async () => {
    const urls = serve(() =>
      json({
        runs: [
          row(1),
          row(2, { mode: "live", status: "stopped" }),
          row(3, { mode: "signal", status: "failed" }),
        ],
        total: 3,
      }),
    );
    open("/strategies");
    const first = await screen.findByRole("link", { name: row(1).run_id });
    expect(historyQuery(urls)?.get("running")).toBe("false");
    const heads = screen.getAllByRole("columnheader").map((h) => h.textContent);
    expect(heads.slice(0, 3)).toEqual(["Created", "Kind", "Status"]);
    const cells = (id: number) =>
      within(
        screen.getByRole("link", { name: row(id).run_id }).closest("tr") as HTMLElement,
      ).getAllByRole("cell");
    expect([cells(1)[1]?.textContent, cells(1)[2]?.textContent]).toEqual([
      "backtest",
      "✓ Completed",
    ]);
    expect([cells(2)[1]?.textContent, cells(2)[2]?.textContent]).toEqual(["live", "■ Stopped"]);
    expect([cells(3)[1]?.textContent, cells(3)[2]?.textContent]).toEqual(["signal", "✕ Failed"]);
    expect(first).toBeInTheDocument();
  });

  it("AC-24: a live run that ends leaves Live now and shows in History with no reload", async () => {
    const run = row(4, {
      mode: "live",
      status: "running",
      position: null,
      terminal_off_since: null,
    });
    const state = { ended: false };
    serve(
      () =>
        json(
          state.ended
            ? { runs: [{ ...run, status: "stopped" }], total: 1 }
            : { runs: [], total: 0 },
        ),
      () => json(state.ended ? { runs: [], total: 0 } : { runs: [run], total: 1 }),
    );
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      open("/strategies");
      await screen.findByRole("heading", { name: /Live now/ });
      expect(screen.getByText("No runs yet")).toBeInTheDocument();
      state.ended = true;
      await act(() => vi.advanceTimersByTimeAsync(3100));
      await waitFor(() => expect(screen.queryByRole("heading", { name: /Live now/ })).toBeNull());
      const ended = within(
        (await screen.findByRole("link", { name: run.run_id })).closest("tr") as HTMLElement,
      ).getAllByRole("cell");
      expect([ended[1]?.textContent, ended[2]?.textContent]).toEqual(["live", "■ Stopped"]);
    } finally {
      vi.useRealTimers();
    }
  });

  it("AC-23: shows no Live now table while no run of the selection is running", async () => {
    serve(() => json({ runs: [row(1)], total: 1 }));
    open("/strategies/margin_zone_e50/eurusd_a");
    await screen.findByRole("link", { name: row(1).run_id });
    expect(screen.queryByText("Live now")).toBeNull();
  });
});

const SAVED = {
  types: [
    {
      type: "margin_zone_e50",
      version: 2,
      runs: 1,
      strategies: [
        {
          name: "eurusd_a",
          config: "strategies/margin_zone_e50/eurusd_a.json",
          runs: 1,
          tier: "rare",
          saved: true,
        },
        { name: "old_one", config: null, runs: 1, tier: "rare", saved: null },
      ],
    },
    { type: "sample_ma_cross", version: 1, runs: 0, strategies: [] },
  ],
};

describe("Start live…", () => {
  const empty = (url: URL) =>
    url.pathname.includes("/jobs") ? json({ jobs: [] }) : json({ runs: [], total: 0 });

  it("AC-2: opens Launch in Live on the path's config, its type's defaults or the first type", async () => {
    serve(empty, empty, () => SAVED, true);
    const router = open("/strategies/margin_zone_e50/eurusd_a");
    await userEvent.click(await screen.findByRole("link", { name: "Start live…" }));
    expect(router.state.location.pathname + router.state.location.search).toBe(
      "/launch?config=margin_zone_e50/eurusd_a&mode=live",
    );
  });

  it("AC-2: a type alone opens its defaults, a config without a file too", async () => {
    serve(empty, empty, () => SAVED, true);
    open("/strategies/sample_ma_cross");
    expect(await screen.findByRole("link", { name: "Start live…" })).toHaveAttribute(
      "href",
      "/launch?type=sample_ma_cross&mode=live",
    );
  });

  it("AC-2: a config with no file opens its type's defaults", async () => {
    serve(empty, empty, () => SAVED, true);
    open("/strategies/margin_zone_e50/old_one");
    await waitFor(() =>
      expect(screen.getByRole("link", { name: "Start live…" })).toHaveAttribute(
        "href",
        "/launch?type=margin_zone_e50&mode=live",
      ),
    );
  });

  it("AC-2: a name the strategies list does not hold opens its type's defaults", async () => {
    serve(empty, empty, () => SAVED, true);
    open("/strategies/margin_zone_e50/never_saved");
    await waitFor(() =>
      expect(screen.getByRole("link", { name: "Start live…" })).toHaveAttribute(
        "href",
        "/launch?type=margin_zone_e50&mode=live",
      ),
    );
  });

  it("AC-2: no type in the path opens the first type's defaults", async () => {
    serve(empty, empty, () => SAVED, true);
    open("/strategies");
    expect(await screen.findByRole("link", { name: "Start live…" })).toHaveAttribute(
      "href",
      "/launch?type=margin_zone_e50&mode=live",
    );
  });

  it("AC-43: shows no Start live… where writes are not allowed", async () => {
    serve(empty, empty, () => SAVED, false);
    open("/strategies/margin_zone_e50");
    await screen.findByText("History");
    expect(screen.queryByRole("link", { name: "Start live…" })).toBeNull();
  });
});
