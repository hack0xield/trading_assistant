import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { Drift, Run } from "@/api/queries";
import { I18nProvider } from "@/lib/i18n";
import { DriftTab, driftKey } from "./DriftTab";
import { RunTabs } from "./RunTabs";

const RUN_ID = "01JFZ8M3QK7T2V9C4XWB6N5RDX";
const REPLAY_ID = "01JFZ8M3QK7T2V9C4XWB6N5RDY";
const COSTS = {
  spread_points: 12,
  min_spread_points: 5,
  commission_per_lot: 3.5,
  slippage_points: 0,
};

const leg = (over: object = {}) => ({
  trade: 1,
  entry_time: "2026-12-14T10:00:00Z",
  entry_price: 1.06644,
  exit_time: "2026-12-14T12:00:00Z",
  exit_price: 1.07418,
  exit_reason: "take_profit",
  volume: 1,
  net_usd: 758.4,
  ...over,
});

const SUMMARY = {
  cutoff_utc: "2026-12-14T18:00:00Z",
  run_trades: 3,
  replay_trades: 3,
  paired: 1,
  missed: 1,
  extra: 1,
  missed_reasons: { rejected: 1 },
  extra_reasons: { no_order: 1 },
  run_net_usd: 100,
  replay_net_usd: 130.5,
  net_difference_usd: -30.5,
  paired_usd: -20.25,
  missed_usd: -5.25,
  extra_usd: -5,
  entry_slippage_points: 1.5,
  exit_slippage_points: -0.25,
  extra_costs_usd: 7,
};

const ROWS = [
  {
    result: "extra",
    reason: "no_order",
    direction: "short",
    step_utc: null,
    run: leg({
      entry_time: "2026-12-14T15:00:00Z",
      exit_time: null,
      exit_price: null,
      exit_reason: "open",
      net_usd: null,
    }),
    replay: null,
    entry_slippage_points: null,
    exit_slippage_points: null,
    extra_costs_usd: null,
    net_difference_usd: null,
  },
  {
    result: "missed",
    reason: "rejected",
    direction: "long",
    step_utc: null,
    run: null,
    replay: leg({ entry_time: "2026-12-14T13:00:00Z", net_usd: -5.25 }),
    entry_slippage_points: null,
    exit_slippage_points: null,
    extra_costs_usd: null,
    net_difference_usd: 5.25,
  },
  {
    result: "paired",
    reason: null,
    direction: "long",
    step_utc: null,
    run: leg({ net_usd: 100 }),
    replay: leg({ entry_price: 1.06629, net_usd: 120.25 }),
    entry_slippage_points: 15,
    exit_slippage_points: -3,
    extra_costs_usd: 7,
    net_difference_usd: -20.25,
  },
];

const REPLAY = {
  run_id: REPLAY_ID,
  link: null,
  costs: COSTS,
  started_utc: "2026-12-14T18:05:00Z",
  cutoff_utc: "2026-12-14T18:00:00Z",
};

const drift = (over: Partial<Drift> = {}): Drift => ({
  run_id: RUN_ID,
  mode: "live",
  cutoff_utc: "2026-12-14T18:00:00Z",
  offer: COSTS,
  job: null,
  replay: null,
  comparison: null,
  ...over,
});
const withReplay = (over: Partial<Drift> = {}) =>
  drift({
    job: { job_id: "j1", status: "done", error: null },
    replay: REPLAY,
    comparison: { summary: SUMMARY, rows: ROWS },
    ...over,
  } as Partial<Drift>);

const json = (body: unknown) =>
  new Response(JSON.stringify(body), { headers: { "content-type": "application/json" } });

/** `answers` are the drift answers in turn; the last one repeats. */
function serve(answers: Drift[], writes = true) {
  let n = 0;
  const fetch = vi.fn((request: Request) => {
    const path = new URL(request.url).pathname;
    if (path.endsWith("/access")) return json({ writes });
    if (path.endsWith("/drift")) return json(answers[Math.min(n++, answers.length - 1)]);
    return json({});
  });
  vi.stubGlobal("fetch", fetch);
  return fetch;
}

afterEach(() => vi.unstubAllGlobals());

function show(
  answers: Drift[] = [drift()],
  { writes = true, narrow = false }: { writes?: boolean; narrow?: boolean } = {},
) {
  const fetch = serve(answers, writes);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const onCheck = vi.fn();
  const onSelect = vi.fn();
  render(
    <I18nProvider>
      <QueryClientProvider client={client}>
        <MemoryRouter>
          <DriftTab
            runId={RUN_ID}
            zone="UTC"
            digits={5}
            narrow={narrow}
            onSelect={onSelect}
            onCheck={onCheck}
          />
        </MemoryRouter>
      </QueryClientProvider>
    </I18nProvider>,
  );
  return { onCheck, onSelect, fetch };
}

describe("Drift tab", () => {
  // AC-1
  it("AC-1: live and signal runs show Drift between Breakdown and Run details, a backtest does not", () => {
    const tabsOf = (mode: string) => {
      const client = new QueryClient();
      const run = {
        record: { mode, instrument: { symbol: "EURUSD", digits: 5 } },
      } as unknown as Run;
      vi.stubGlobal(
        "fetch",
        vi.fn(() => json({ trades: [], total: 0 })),
      );
      const view = render(
        <I18nProvider>
          <QueryClientProvider client={client}>
            <RunTabs runId={RUN_ID} run={run} zone="UTC" tab="trades" onOpenTab={vi.fn()} />
          </QueryClientProvider>
        </I18nProvider>,
      );
      const names = screen.getAllByRole("tab").map((x) => x.textContent?.replace(/[\d,⚠✕ ]+$/, ""));
      view.unmount();
      return names;
    };
    for (const mode of ["live", "signal"])
      expect(tabsOf(mode)).toEqual([
        "Trades",
        "Orders",
        "Signals",
        "Log",
        "Breakdown",
        "Drift",
        "Run details",
      ]);
    expect(tabsOf("backtest")).not.toContain("Drift");
  });

  // AC-2, AC-3
  it("AC-2: with no replay it says no check has run, and AC-3 shows Check drift", async () => {
    const { onCheck } = show();
    expect(await screen.findByText(/No drift check has been run/)).toBeTruthy();
    const button = await screen.findByRole("button", { name: "Check drift" });
    expect((button as HTMLButtonElement).disabled).toBe(false);
    await userEvent.click(button);
    expect(onCheck).toHaveBeenCalledTimes(1);
  });
  it("AC-3: with a replay the button reads Check again, and works while the run runs or ended", async () => {
    show([withReplay()]);
    expect(await screen.findByRole("button", { name: "Check again" })).toBeTruthy();
  });
  it("AC-4: a run with no bar after its start gets the button disabled and a note", async () => {
    show([drift({ cutoff_utc: null })]);
    const button = await screen.findByRole("button", { name: "Check drift" });
    expect((button as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getByText(/Nothing to compare yet/)).toBeTruthy();
  });
  it("AC-5: without writes the comparison shows and no button", async () => {
    show([withReplay()], { writes: false });
    expect(await screen.findByText("Missed · rejected")).toBeTruthy();
    expect(screen.queryByRole("button", { name: /Check/ })).toBeNull();
  });

  // AC-10
  it("AC-10: a queued job shows its status and job link, disables the button and asks again every 2 s", async () => {
    const { fetch } = show([
      drift({ job: { job_id: "j7", status: "running", error: null } }),
      withReplay({ job: { job_id: "j7", status: "done", error: null } }),
    ]);
    const status = await screen.findByTestId("drift-job");
    expect(status.textContent).toContain("Replay running");
    expect(within(status).getByRole("link", { name: "Job page" }).getAttribute("href")).toBe(
      "/jobs/j7",
    );
    expect(
      (screen.getByRole("button", { name: "Check drift" }) as HTMLButtonElement).disabled,
    ).toBe(true);
    await waitFor(() => expect(screen.getByRole("button", { name: "Check again" })).toBeTruthy(), {
      timeout: 4000,
    });
    const asked = fetch.mock.calls.filter(([r]) => new URL(r.url).pathname.endsWith("/drift"));
    expect(asked).toHaveLength(2);
    expect(
      (screen.getByRole("button", { name: "Check again" }) as HTMLButtonElement).disabled,
    ).toBe(false);
  }, 8000);

  it("AC-10: a done job shows its done status beside the job link", async () => {
    show([withReplay({ job: { job_id: "j9", status: "done", error: null } })]);
    const status = await screen.findByTestId("drift-job");
    expect(status.textContent).toContain("Replay done");
    expect(within(status).getByRole("link", { name: "Job page" }).getAttribute("href")).toBe(
      "/jobs/j9",
    );
  });

  // AC-11
  it("AC-11: a failed job shows its status and error, the earlier comparison and an enabled button", async () => {
    show([withReplay({ job: { job_id: "j8", status: "failed", error: "no bars" } })]);
    const strip = await screen.findByTestId("drift-failed");
    expect(strip.textContent).toContain("Replay failed");
    expect(strip.textContent).toContain("no bars");
    expect(screen.getByText("Missed · rejected")).toBeTruthy();
    expect(
      (screen.getByRole("button", { name: "Check again" }) as HTMLButtonElement).disabled,
    ).toBe(false);
  });

  // AC-27
  it("AC-27: the header and the summary show the API numbers", async () => {
    show([withReplay()]);
    await screen.findByText("Missed · rejected");
    expect(screen.getByText(/Cut-off:/).textContent).toContain("2026-12-14 18:00");
    expect(
      screen.getByRole("link", { name: /Replay 01JFZ8M3QK7T2V9C4XWB6N5RDY/ }).getAttribute("href"),
    ).toBe(`/runs/${REPLAY_ID}`);
    expect(
      screen.getByText(/spread 12 · min spread 5 · commission 3.5\/lot · slippage 0/),
    ).toBeTruthy();
    expect(screen.getByText(/Started:/).textContent).toContain("2026-12-14 18:05");
    const value = (label: string) =>
      screen.getByText(label, { selector: "dt" }).nextElementSibling?.textContent;
    expect(value("Net difference, USD")).toBe("−30.50");
    expect(value("Run trades")).toBe("3");
    expect(value("Paired")).toBe("1");
    expect(value("Missed")).toBe("1 · rejected 1");
    expect(value("Extra")).toBe("1 · no order 1");
    expect(value("Run net, USD")).toBe("+100.00");
    expect(value("Replay net, USD")).toBe("+130.50");
    expect(value("Paired trades, USD")).toBe("−20.25");
    expect(value("Missed trades, USD")).toBe("−5.25");
    expect(value("Extra trades, USD")).toBe("−5.00");
    expect(value("Entry slippage, avg pts")).toBe("+1.5");
    expect(value("Exit slippage, avg pts")).toBe("−0.3");
    expect(value("Extra costs, USD")).toBe("+7.00");
  });

  // AC-29, AC-32
  it("AC-29: one row per entry, newest first, a side the row lacks reads — and open exits read open", async () => {
    show([withReplay()]);
    await screen.findByText("Missed · rejected");
    const rows = within(screen.getByRole("table")).getAllByRole("row").slice(1);
    expect(rows.map((r) => r.children[0]?.textContent)).toEqual([
      "Extra · no order",
      "Missed · rejected",
      "Paired",
    ]);
    const cells = (r: HTMLElement) => [...r.children].map((c) => c.textContent);
    expect(cells(rows[2] as HTMLElement)).toEqual([
      "Paired",
      "▲ Long",
      "2026-12-14 10:00",
      "2026-12-14 10:00",
      "1.06644",
      "1.06629",
      "+15",
      "2026-12-14 12:00",
      "2026-12-14 12:00",
      "1.07418",
      "1.07418",
      "take_profit",
      "take_profit",
      "−3",
      "1.00",
      "1.00",
      "+7.00",
      "+100.00",
      "+120.25",
      "−20.25",
    ]);
    expect(cells(rows[1] as HTMLElement).slice(2, 7)).toEqual([
      "—",
      "2026-12-14 13:00",
      "—",
      "1.06644",
      "—",
    ]);
    const extra = cells(rows[0] as HTMLElement);
    expect(extra.slice(7, 14)).toEqual(["—", "—", "—", "—", "open", "—", "—"]);
    expect(extra.at(-1)).toBe("—");
  });

  // AC-30
  it("AC-30: a click or Enter on a row selects it", async () => {
    const { onSelect } = show([withReplay()]);
    await screen.findByText("Missed · rejected");
    const row = screen.getByText("Missed · rejected").closest("tr") as HTMLElement;
    await userEvent.click(row);
    expect(onSelect).toHaveBeenLastCalledWith(ROWS[1]);
    row.focus();
    await userEvent.keyboard("{Enter}");
    expect(onSelect).toHaveBeenCalledTimes(2);
    expect(driftKey(ROWS[1] as never)).toBe("drift:missed:long:2026-12-14T13:00:00Z");
  });

  // AC-31
  it("AC-31: neither side trading shows the header and one line, no table", async () => {
    show([
      withReplay({
        comparison: {
          summary: { ...SUMMARY, run_trades: 0, replay_trades: 0, paired: 0, missed: 0, extra: 0 },
          rows: [],
        },
      }),
    ]);
    expect(await screen.findByText(/Neither the run nor the replay traded/)).toBeTruthy();
    expect(screen.getByText(/Cut-off:/)).toBeTruthy();
    expect(screen.queryByRole("table")).toBeNull();
  });

  // AC-33
  it("AC-33: on a phone each row is two lines", async () => {
    const { onSelect } = show([withReplay()], { narrow: true });
    await screen.findByText(/Missed · rejected/);
    const row = screen.getByText(/^Paired · /).closest("button") as HTMLElement;
    expect(row.textContent).toBe("Paired · ▲ Long−20.25+15 / −3 pts2026-12-14 10:00");
    await userEvent.click(row);
    expect(onSelect).toHaveBeenCalledWith(ROWS[2]);
  });
});
