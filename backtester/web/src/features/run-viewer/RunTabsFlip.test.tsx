import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { Run, Trade } from "@/api/queries";
import { I18nProvider } from "@/lib/i18n";
import { RunTabs } from "./RunTabs";

const RUN_ID = "01JFZ8M3QK7T2V9C4XWB6N5RDX";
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

/** `total` trades by `sort` and `offset`, as the API answers them. */
const trades = (url: URL, total: number) => {
  const offset = Number(url.searchParams.get("offset"));
  const desc = url.searchParams.get("sort") === "desc";
  const ns = Array.from({ length: total }, (_, i) => (desc ? total - i : i + 1));
  return { trades: ns.slice(offset, offset + 50).map(trade), total };
};
const ORDERS = (url: URL) => {
  const n = url.searchParams.get("sort") === "desc" ? 2 : 1;
  const one = (v: unknown) => [v];
  return {
    orders: {
      order_id: one(1000 + n),
      time: one(1678676400),
      event: one("placed"),
      type: one("buy_stop"),
      side: one("buy"),
      volume: one(1),
      price: one(1.06644),
      sl: one(null),
      tp: one(null),
      expires: one(null),
      oco: one(null),
      fill_price: one(null),
      reason: one(null),
    },
    total: 2,
  };
};

const json = (body: unknown) =>
  new Response(JSON.stringify(body), { headers: { "content-type": "application/json" } });

/** Answers the run's tables; `trades` may return a promise to hold an answer back, or a status. */
function serve(answerTrades: (url: URL) => unknown | number | Promise<unknown | number>) {
  const fetch = vi.fn(async (request: Request) => {
    const url = new URL(request.url);
    const name = url.pathname.split("/").pop();
    if (name === "log") return json({ recorded: true, counts: { info: 0, warning: 0, error: 0 } });
    if (name === "orders") return json(ORDERS(url));
    if (name === "signals") return json({ signals: [], total: 0 });
    const a = await answerTrades(url);
    return typeof a === "number" ? new Response("{}", { status: a }) : json(a);
  });
  vi.stubGlobal("fetch", fetch);
  return fetch;
}
const asked = (fetch: ReturnType<typeof serve>, name: string) =>
  fetch.mock.calls
    .map(([r]) => new URL(r.url))
    .filter((u) => u.pathname.endsWith(`/${name}`))
    .map((u) => `${u.searchParams.get("sort")} ${u.searchParams.get("offset")}`);

/** A promise per `sort offset` that the test releases with the answer it was held for. */
function held() {
  const waiting = new Map<string, () => void>();
  const hold = (key: string, body: unknown) =>
    new Promise((resolve) => waiting.set(key, () => resolve(body)));
  const release = (key: string) => waiting.get(key)?.();
  return { hold, release, has: (key: string) => waiting.has(key) };
}

/** What the Trades panel shows after every DOM change: range, sort, then rows, placeholders or
 * error — the path of a flip, not only its end (D-3, spec 7.2). */
function record() {
  const frames: string[] = [];
  const frame = () => {
    const panel = document.querySelector("[role=tabpanel]");
    if (!panel) return "no panel";
    const range = panel.querySelector("[data-testid=pager-top]")?.textContent;
    const ranged = range?.match(/\d+–\d+ of \d+/)?.[0] ?? "-";
    const top = [...panel.querySelectorAll("[data-testid=pager-top] button")];
    const button = panel.querySelector("th button") ?? top.find((b) => !b.ariaLabel);
    const sort = button?.textContent ?? "-";
    const ph = panel.querySelectorAll("[data-testid=row-placeholder]");
    const rows = panel.querySelectorAll(
      "tbody tr:not([data-testid=row-placeholder]), ul > li:not([data-testid=row-placeholder])",
    );
    const body = ph.length
      ? `placeholder×${ph.length}`
      : rows.length
        ? `rows from #${rows[0]?.textContent?.match(/\d+/)?.[0]}`
        : panel.querySelector("[data-testid=tab-loading]")
          ? "skeleton"
          : "none";
    const err = panel.querySelector("[role=alert]") ? " | error" : "";
    return `${ranged} | ${sort} | ${body}${err}`;
  };
  const push = () => {
    const f = frame();
    if (frames.at(-1) !== f) frames.push(f);
  };
  push();
  const observer = new MutationObserver(push);
  observer.observe(document.body, {
    subtree: true,
    childList: true,
    characterData: true,
    attributes: true,
  });
  return {
    frames,
    stop: async () => {
      await new Promise((r) => setTimeout(r, 30));
      push();
      observer.disconnect();
      return frames;
    },
  };
}

function show() {
  return render(
    <I18nProvider>
      <QueryClientProvider
        client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
      >
        <RunTabs runId={RUN_ID} run={run} zone="UTC" tab="trades" onOpenTab={vi.fn()} />
      </QueryClientProvider>
    </I18nProvider>,
  );
}
const narrowScreen = () =>
  vi.stubGlobal("matchMedia", () => ({
    matches: true,
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
  }));
const flip = async (name: string) => userEvent.click(screen.getByRole("button", { name }));

afterEach(() => vi.unstubAllGlobals());

// B6-one-paint AC-16–AC-18, 6.9–6.12
describe("RunTabs flip", () => {
  it("AC-16, 6.10: each table with rows preloads its first page in the other order once; an empty one does not", async () => {
    const fetch = serve((url) => trades(url, 60));
    show();
    await screen.findByRole("button", { name: "# ↑" });
    await waitFor(() => expect(asked(fetch, "orders")).toEqual(["asc 0", "desc 0"]));
    expect(asked(fetch, "trades")).toEqual(["asc 0", "desc 0"]);
    expect(asked(fetch, "signals")).toEqual(["asc 0"]);
    const limits = fetch.mock.calls.map(([r]) => new URL(r.url).searchParams.get("limit"));
    expect(limits.filter((l) => l !== null && l !== "50")).toEqual([]);
    // paging on loads no further preload
    await userEvent.click(
      within(screen.getByTestId("pager-top")).getByRole("button", { name: "Next page" }),
    );
    await screen.findAllByText("51–60 of 60");
    expect(asked(fetch, "trades")).toEqual(["asc 0", "desc 0", "asc 50"]);
  });

  it("AC-17, 7.1: a flip onto the held page shows its rows at once, with no request and no placeholder", async () => {
    const fetch = serve((url) => trades(url, 60));
    show();
    await screen.findByRole("button", { name: "# ↑" });
    await waitFor(() => expect(asked(fetch, "trades")).toEqual(["asc 0", "desc 0"]));
    await new Promise((r) => setTimeout(r, 0));
    const rec = record();
    await flip("# ↑");
    expect(await rec.stop()).toEqual([
      "1–50 of 60 | # ↑ | rows from #1",
      "1–50 of 60 | # ↓ | rows from #60",
    ]);
    expect(asked(fetch, "trades")).toEqual(["asc 0", "desc 0"]);
    // and back: the first order's page is held too
    const back = record();
    await flip("# ↓");
    expect((await back.stop()).at(-1)).toBe("1–50 of 60 | # ↑ | rows from #1");
    expect(back.frames).toHaveLength(2);
    expect(asked(fetch, "trades")).toEqual(["asc 0", "desc 0"]);
  });

  it("AC-18, 6.12: a flip while the preload is in flight keeps the bars and count with 50 placeholder rows, never the old rows", async () => {
    const h = held();
    const fetch = serve((url) =>
      url.searchParams.get("sort") === "desc" ? h.hold("desc 0", trades(url, 60)) : trades(url, 60),
    );
    show();
    await screen.findByRole("button", { name: "# ↑" });
    await waitFor(() => expect(h.has("desc 0")).toBe(true));
    const rec = record();
    await flip("# ↑");
    await screen.findAllByTestId("row-placeholder");
    expect(screen.getByRole("tab", { name: /Trades\s*60/ })).toBeTruthy();
    expect(screen.getAllByText("1–50 of 60")).toHaveLength(2);
    for (const row of screen.getAllByTestId("row-placeholder"))
      expect(row).toHaveAttribute("aria-hidden", "true");
    h.release("desc 0");
    await screen.findByText("60", { selector: "td" });
    expect(await rec.stop()).toEqual([
      "1–50 of 60 | # ↑ | rows from #1",
      "1–50 of 60 | # ↓ | placeholder×50",
      "1–50 of 60 | # ↓ | rows from #60",
    ]);
    expect(asked(fetch, "trades")).toEqual(["asc 0", "desc 0"]);
  });

  it("AC-18: on a phone the placeholders are two-line rows of the page's count", async () => {
    narrowScreen();
    const h = held();
    serve((url) =>
      url.searchParams.get("sort") === "desc" ? h.hold("desc 0", trades(url, 7)) : trades(url, 7),
    );
    show();
    await screen.findByRole("button", { name: "↑ Oldest first" });
    const rec = record();
    await flip("↑ Oldest first");
    const ph = await screen.findAllByTestId("row-placeholder");
    expect(ph[0]?.tagName).toBe("LI");
    h.release("desc 0");
    await screen.findByRole("button", { name: "↓ Newest first" });
    await waitFor(() => expect(screen.queryByTestId("row-placeholder")).toBeNull());
    expect(await rec.stop()).toEqual([
      "1–7 of 7 | ↑ Oldest first | rows from #1",
      "1–7 of 7 | ↓ Newest first | placeholder×7",
      "1–7 of 7 | ↓ Newest first | rows from #7",
    ]);
  });

  it("6.9: a failed preload shows nothing; the flip asks again with placeholders, then the error strip", async () => {
    const h = held();
    let failures = 0;
    const fetch = serve((url) => {
      if (url.searchParams.get("sort") === "asc") return trades(url, 60);
      failures += 1;
      return failures === 1 ? 500 : h.hold("desc 0 again", 500);
    });
    show();
    await screen.findByRole("button", { name: "# ↑" });
    await waitFor(() => expect(asked(fetch, "trades")).toEqual(["asc 0", "desc 0"]));
    await new Promise((r) => setTimeout(r, 0));
    expect(screen.queryByRole("alert")).toBeNull();
    const rec = record();
    await flip("# ↑");
    await waitFor(() => expect(h.has("desc 0 again")).toBe(true));
    h.release("desc 0 again");
    await screen.findByRole("alert");
    expect(await rec.stop()).toEqual([
      "1–50 of 60 | # ↑ | rows from #1",
      "1–50 of 60 | # ↓ | placeholder×50",
      "- | - | none | error",
    ]);
    expect(asked(fetch, "trades")).toEqual(["asc 0", "desc 0", "desc 0"]);
  });

  it("6.11: a table of 50 rows or fewer preloads once and the flip reverses its one page", async () => {
    const fetch = serve((url) => trades(url, 2));
    show();
    await screen.findByRole("button", { name: "# ↑" });
    await waitFor(() => expect(asked(fetch, "trades")).toEqual(["asc 0", "desc 0"]));
    await new Promise((r) => setTimeout(r, 0));
    const rec = record();
    await flip("# ↑");
    expect(await rec.stop()).toEqual([
      "1–2 of 2 | # ↑ | rows from #1",
      "1–2 of 2 | # ↓ | rows from #2",
    ]);
    expect(asked(fetch, "trades")).toEqual(["asc 0", "desc 0"]);
  });
});
