import "@testing-library/jest-dom/vitest";
import { QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { createQueryClient, keys } from "../../api/client";
import type { CardJob, CardPart, RunSummary } from "../../api/types";
import { ResultCard } from "./ResultCard";

// The device is elsewhere: every time comes from the trader's zone, Kyiv (UTC+02:00 in December).
beforeEach(() => vi.stubEnv("TZ", "America/New_York"));
afterEach(() => {
  cleanup();
  vi.unstubAllEnvs();
});

const LINK = "https://bt.example/runs/R1?x=1&y=%20";

const job = (more: Partial<CardJob> = {}): CardJob => ({
  job_id: "J1",
  status: "done",
  run_id: "R1",
  strategy: "margin_zone_e50/eurusd_c",
  overrides: null,
  config: { instruments: ["EURUSD"], timeframes: ["M5", "H4"] },
  from: "2025-01-02",
  to: "2025-06-30",
  link: LINK,
  created_utc: "2026-12-25T12:10:00Z",
  finished_utc: "2026-12-25T12:12:00Z",
  ...more,
});

const summary = (more: Partial<RunSummary> = {}): RunSummary => ({
  run_id: "R1",
  link: LINK,
  type: "margin_zone_e50",
  strategy: "eurusd_c",
  symbol: "EURUSD",
  timeframes: ["M5", "H4"],
  from: "2025-01-02",
  to: "2025-06-30",
  tier: "rare",
  created_utc: "2026-12-25T12:12:00Z",
  metrics: {
    net_usd: 1284.5,
    trades: 46,
    win_rate: 0.413,
    profit_factor: 1.62,
    avg_r: 0.38,
    max_drawdown_pct: 4.8,
    max_drawdown_usd: 486.2,
  },
  warnings: 0,
  ...more,
});

function show(more: Partial<CardPart> = {}, zone = "Europe/Kyiv") {
  const client = createQueryClient();
  client.setQueryDefaults(keys.profile, { staleTime: Number.POSITIVE_INFINITY });
  client.setQueryData(keys.profile, { time_zone: zone });
  render(
    <QueryClientProvider client={client}>
      <ResultCard
        card={{
          type: "card",
          key: "J1",
          job: job(),
          summary: summary(),
          summary_error: null,
          read_at: "2026-12-25T12:30:12.000Z",
          ...more,
        }}
      />
    </QueryClientProvider>,
  );
  return screen.getByRole("article");
}

/** The value beside the label `label`. */
const stat = (label: string) => screen.getByText(label, { selector: "dt" }).parentElement;

const link = () => screen.queryByRole("link", { name: /Open run/ });

test("bc_ac14_ shows a done job's head, figures and run ID as the design formats them", () => {
  const card = show({
    job: job({ overrides: { params: { stop_points: 30 }, risk: { volume: 2 } } }),
  });

  expect(card).toHaveTextContent("✓Backtest done");
  expect(card).toHaveTextContent("14:12");
  expect(card).toHaveTextContent("margin_zone_e50/eurusd_c · stop_points 30 · risk.volume 2");
  expect(screen.getByText("rare")).toBeInTheDocument();
  expect(card).toHaveTextContent("EURUSD · M5 + H4 · 2025-01-02 → 2025-06-30");
  expect(screen.getByText("+1,284.50")).toHaveClass("text-profit");
  expect(stat("Trades")).toHaveTextContent("Trades46");
  expect(stat("Win rate")).toHaveTextContent("41.3%");
  expect(stat("Profit factor")).toHaveTextContent("1.62");
  expect(stat("Avg R")).toHaveTextContent("0.38R");
  expect(screen.getByText("−4.8%")).toHaveClass("text-loss");
  expect(stat("Max DD")).toHaveTextContent("−486.20 USD");
  expect(card).toHaveTextContent("run R1");
  expect(card).not.toHaveTextContent("warning");
  expect(card).not.toHaveTextContent("Same inputs");
});

test("bc_ac14_ signs a loss and shows a dash for a null value", () => {
  show({
    summary: summary({
      metrics: { net_usd: -318.4, trades: 0, win_rate: null, profit_factor: null, avg_r: -0.09 },
    }),
  });

  expect(screen.getByText("−318.40")).toHaveClass("text-loss");
  expect(stat("Trades")).toHaveTextContent("Trades0");
  expect(stat("Win rate")).toHaveTextContent("Win rate—");
  expect(stat("Profit factor")).toHaveTextContent("—");
  expect(stat("Avg R")).toHaveTextContent("−0.09R");
  expect(stat("Max DD")).toHaveTextContent("Max DD——");
});

test("bc_ac14_ counts the warnings and names the run it reused", () => {
  const card = show({ job: job({ reused: true }), summary: summary({ warnings: 2 }) });

  expect(card).toHaveTextContent("2 warnings. See them in the run’s Log.");
  expect(card).toHaveTextContent(
    "Same inputs as the run of 2026-12-25 14:12 (UTC+02:00), so it opened that run instead of running again.",
  );
});

test("bc_ac14_ shows a run that no job card covers from its summary", () => {
  const card = show({ key: "R1", job: null, read_at: null });

  expect(card).toHaveTextContent("Backtest done");
  expect(card).toHaveTextContent("14:12");
  expect(card).toHaveTextContent("margin_zone_e50/eurusd_c");
  expect(card).toHaveTextContent("EURUSD · M5 + H4 · 2025-01-02 → 2025-06-30");
  expect(screen.getByText("+1,284.50")).toBeInTheDocument();
  expect(link()).toHaveAttribute("href", LINK);
});

const running = (more: Partial<CardJob>) =>
  show({
    job: job({ status: "running", run_id: null, link: null, finished_utc: null, ...more }),
    summary: null,
  });

test.each([
  // 3 of the 6 months January to June; 3 of the 7 months to July is 42.86%.
  ["2025-06-30", "50", "3 of 6"],
  ["2025-07-01", "43", "3 of 7"],
])("bc_ac14_ shows the months a running job has processed up to %s", (to, percent, months) => {
  const card = running({ progress: "processed 2025-03", to });

  expect(card).toHaveTextContent(`◌Running · ${percent}%`);
  expect(screen.getByRole("progressbar")).toHaveAttribute("aria-valuenow", percent);
  expect(card).toHaveTextContent(
    `${months} months simulated · updated 14:30. Results appear in this chat when it finishes.`,
  );
  expect(card).toHaveTextContent("14:10");
  expect(card).toHaveTextContent("job J1");
  expect(screen.queryByText("Net P&L, USD")).not.toBeInTheDocument();
  expect(link()).not.toBeInTheDocument();
});

test.each([
  ["running", "loading data", "loading data · updated 14:30."],
  ["running", null, "Updated 14:30."],
  ["queued", "processed 2025-03", "Waiting to start · updated 14:30."],
] as const)(
  "bc_ac14_ shows no percentage or bar for a %s job with progress %s",
  (status, progress, line) => {
    const card = running({ status, progress });

    expect(card).toHaveTextContent(line);
    expect(card).not.toHaveTextContent("%");
    expect(screen.queryByRole("progressbar")).not.toBeInTheDocument();
  },
);

test("bc_ac17_ shows a failed job's error and code, with no figures and no link", () => {
  const card = show({
    job: job({ status: "failed", error: "No price data.", error_code: "no_price_data" }),
    summary: null,
  });

  expect(card).toHaveTextContent("✕Backtest failed");
  expect(card).toHaveTextContent("No price data. no_price_data");
  expect(card).toHaveTextContent("job J1");
  expect(screen.queryByText("Net P&L, USD")).not.toBeInTheDocument();
  expect(link()).not.toBeInTheDocument();
});

test("bc_ac17_ shows a cancelled job as cancelled, with no figures and no link", () => {
  const card = show({ job: job({ status: "cancelled" }), summary: null });

  expect(card).toHaveTextContent("■Backtest cancelled");
  expect(card).toHaveTextContent(
    "Cancelled before it finished, so it has no figures and no run to open.",
  );
  expect(screen.queryByText("Net P&L, USD")).not.toBeInTheDocument();
  expect(link()).not.toBeInTheDocument();
});

test.each([
  [503, "backtester did not answer · HTTP 503."],
  [null, "backtester did not answer."],
])(
  "bc_ac16_ bc_ac18_ says the figures could not be read (status %s) and keeps the link",
  (status, why) => {
    const card = show({
      summary: null,
      summary_error: { reason: "backtester did not answer", status },
    });

    expect(card).toHaveTextContent(
      `Could not read the run’s figures: ${why} Open the run to see them.`,
    );
    expect(screen.queryByText("Net P&L, USD")).not.toBeInTheDocument();
    expect(card).toHaveTextContent("run R1");
    expect(link()).toHaveAttribute("href", LINK);
  },
);

test("bc_ac18_ links the job's link unchanged, and none when it is null", () => {
  show();
  expect(link()).toHaveAttribute("href", LINK);
  cleanup();

  show({ job: job({ link: null }), summary: summary({ link: null }) });
  expect(link()).not.toBeInTheDocument();
});

test("shows the texts of backtester as text, never as HTML", () => {
  const card = show({
    job: job({ status: "failed", error: "<img src=x onerror=alert(1)>", error_code: "x" }),
    summary: null,
  });

  expect(card).toHaveTextContent("<img src=x onerror=alert(1)>");
  expect(card.querySelector("img")).toBeNull();
});

test("st_ac14_ gives every time of a card in the trader's zone, with the offset of that day", () => {
  const card = show(
    { job: job({ reused: true }), summary: summary({ created_utc: "2026-07-01T23:30:00Z" }) },
    "Europe/London",
  );

  expect(card).toHaveTextContent("12:12"); // the head: 12:12Z, London in December
  expect(card).toHaveTextContent("Same inputs as the run of 2026-07-02 00:30 (UTC+01:00)");
});
