import { render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { Run, Trade } from "@/api/queries";
import { I18nProvider } from "@/lib/i18n";
import { KeyStats, StatsGrid } from "./KeyStats";

const METRICS: Run["metrics"] = {
  trades: 42,
  wins: 20,
  win_rate: 0.476,
  net_points: 5231,
  net_usd: 4872.6,
  starting_balance: 100000,
  final_balance: 104872.6,
  max_drawdown_points: 2000,
  max_drawdown_usd: 2914.8,
  max_drawdown_pct: 2.8,
  profit_factor: 1.37,
  expectancy_usd: 116.01,
  avg_r: 0.21,
  max_consecutive_losses: 5,
  worst_day: { day: "2021-11-24", usd: -1184.2 },
};

const trade = (direction: "long" | "short") => ({ direction }) as Trade;
const TRADES = [
  ...Array.from({ length: 19 }, () => trade("long")),
  ...Array.from({ length: 23 }, () => trade("short")),
];

// B2-run-panels AC-17
describe("KeyStats row", () => {
  it("shows the stats in order, signed and coloured, with long and short counts", () => {
    render(<KeyStats metrics={METRICS} trades={TRADES} />);
    const row = within(screen.getByTestId("stats-row"));
    const labels = [
      "Net P&L",
      "Net points",
      "Trades",
      "Win rate",
      "Avg R",
      "Profit factor",
      "Expectancy",
      "Max drawdown",
      "Max losses in a row",
      "Worst day",
    ];
    const shown = screen.getByTestId("stats-row").querySelectorAll("[data-label]");
    expect([...shown].map((s) => s.textContent)).toEqual(labels);

    const net = row.getByText("+4,872.60").closest("span.font-medium, span.font-semibold");
    expect(net).toHaveClass("text-profit");
    expect(row.getByText("+5,231")).toBeInTheDocument();
    expect(row.getByText(/19 ▲ · 23 ▼/)).toBeInTheDocument();
    expect(row.getByText("47.6%")).toBeInTheDocument();
    expect(row.getByText("+0.21R")).toBeInTheDocument();
    expect(row.getByText("1.37")).toBeInTheDocument();
    expect(row.getByText("+116.01").closest("span.font-medium, span.font-semibold")).toHaveClass(
      "text-profit",
    );
    const drawdown = row.getByText("−2,914.80").closest("span.font-medium, span.font-semibold");
    expect(drawdown).toHaveClass("text-loss");
    expect(drawdown).toHaveTextContent("−2.8%");
    expect(row.getByText("5")).toBeInTheDocument();
    const day = row.getByText("−1,184.20").closest("span.font-medium, span.font-semibold");
    expect(day).toHaveClass("text-loss");
    expect(day).toHaveTextContent("2021-11-24");
  });

  it("colours a loss and shows a dash for each null metric", () => {
    const empty: Run["metrics"] = {
      ...METRICS,
      net_usd: -50,
      win_rate: null,
      avg_r: null,
      profit_factor: null,
      expectancy_usd: null,
      max_consecutive_losses: null,
      worst_day: null,
      max_drawdown_pct: null,
    };
    render(<KeyStats metrics={empty} trades={undefined} />);
    const row = within(screen.getByTestId("stats-row"));
    expect(row.getByText("−50.00").closest("span.font-medium, span.font-semibold")).toHaveClass(
      "text-loss",
    );
    expect(row.getAllByText("—")).toHaveLength(6);
    expect(row.queryByText(/▲/)).toBeNull();
  });

  it("shows a run without keys added later as dashes", () => {
    const old = { ...METRICS } as Record<string, unknown>;
    for (const k of ["avg_r", "profit_factor", "expectancy_usd", "worst_day"]) delete old[k];
    render(<KeyStats metrics={old as Run["metrics"]} trades={[]} />);
    expect(within(screen.getByTestId("stats-row")).getAllByText("—").length).toBeGreaterThanOrEqual(
      4,
    );
  });
});

// B2-run-panels AC-35
describe("phone stats", () => {
  it("shows the headline with points and trades", () => {
    render(<KeyStats metrics={METRICS} trades={TRADES} />);
    const head = within(screen.getByTestId("stats-headline"));
    expect(head.getByText("+4,872.60")).toBeInTheDocument();
    expect(head.getByText("+5,231 points · 42 trades")).toBeInTheDocument();
  });

  it("shows the Statistics grid with the final balance", () => {
    render(<StatsGrid metrics={METRICS} trades={TRADES} />);
    const grid = screen.getByTestId("stats-grid");
    expect(within(grid).getByRole("heading", { name: "Statistics" })).toBeInTheDocument();
    expect(within(grid).getByText("Final balance")).toBeInTheDocument();
    expect(within(grid).getByText("104,872.60")).toBeInTheDocument();
    expect(within(grid).queryByText("Net P&L")).toBeNull();
  });
});

// B3-live-view AC-18, AC-19
describe("live stats", () => {
  const position = {
    side: "short" as const,
    volume: 1,
    price: 1.1,
    floating_usd: -8.5,
    as_of: "2026-12-14T10:00:00Z",
  };
  it("AC-18: Open P&L follows Net P&L, closed trades, signed and coloured", () => {
    render(
      <KeyStats
        metrics={METRICS}
        trades={undefined}
        live={{ position, digits: 5, runningMinutes: 125 }}
      />,
    );
    const shown = screen.getByTestId("stats-row").querySelectorAll("[data-label]");
    expect([...shown].slice(0, 2).map((x) => x.textContent)).toEqual([
      "Net P&L, closed trades",
      "Open P&L",
    ]);
    const row = within(screen.getByTestId("stats-row"));
    expect(row.getByText("−8.50")).toHaveClass("text-loss");
    expect(row.getByText(/▼ Short 1 at 1.10000/)).toBeInTheDocument();
  });

  it("AC-18: a flat run shows a dash and Flat", () => {
    render(
      <KeyStats
        metrics={METRICS}
        trades={undefined}
        live={{ position: null, digits: 5, runningMinutes: 125 }}
      />,
    );
    const row = within(screen.getByTestId("stats-row"));
    expect(row.getByText("Flat")).toBeInTheDocument();
    expect(row.getByText("42 closed")).toBeInTheDocument();
  });

  it("AC-19: Running for is last, written as a gap length", () => {
    render(
      <KeyStats
        metrics={METRICS}
        trades={undefined}
        live={{ position, digits: 5, runningMinutes: 125 }}
      />,
    );
    const shown = screen.getByTestId("stats-row").querySelectorAll("[data-label]");
    expect([...shown].at(-1)?.textContent).toBe("Running for");
    expect(within(screen.getByTestId("stats-row")).getByText("2 h 05 m")).toBeInTheDocument();
    expect(
      within(screen.getByTestId("stats-row")).getByText("42 closed · 1 open"),
    ).toBeInTheDocument();
  });
});

// B1-independent-positions AC-32, AC-58, AC-59
describe("hedging stats", () => {
  afterEach(() => localStorage.clear());
  const both: Run["metrics"] = { ...METRICS, max_open_positions: 3, peak_open_risk_usd: 412.5 };
  const open = { count: 2, floating_usd: 0, as_of: "2026-12-14T10:00:00Z" };
  const labels = (id: string) =>
    [...screen.getByTestId(id).querySelectorAll("[data-label]")].map((x) => x.textContent);

  it("ip_ac32_ shows Max open positions and Peak open risk after Worst day, on row and grid", () => {
    render(<KeyStats metrics={both} trades={undefined} />);
    expect(labels("stats-row").slice(-3)).toEqual([
      "Worst day",
      "Max open positions",
      "Peak open risk",
    ]);
    const row = within(screen.getByTestId("stats-row"));
    expect(row.getByText("3")).toBeInTheDocument();
    expect(row.getByText("412.50")).toBeInTheDocument();
  });

  it("ip_ac32_ the phone grid holds both, and a null peak is a dash", () => {
    render(<StatsGrid metrics={{ ...both, peak_open_risk_usd: null }} trades={undefined} />);
    const grid = screen.getByTestId("stats-grid");
    expect(labels("stats-grid")).toContain("Max open positions");
    const peak = [...grid.querySelectorAll("[data-label]")].find(
      (x) => x.textContent === "Peak open risk",
    );
    expect(peak?.nextElementSibling?.textContent).toBe("—");
  });

  it("ip_ac32_ a run without the metrics shows neither", () => {
    render(<KeyStats metrics={METRICS} trades={undefined} />);
    expect(labels("stats-row")).not.toContain("Max open positions");
    expect(labels("stats-row")).not.toContain("Peak open risk");
  });

  it("ip_ac58_ip_ac59_ Open P&L is the summed result with <n> open, even at 0.00", () => {
    render(
      <KeyStats
        metrics={METRICS}
        trades={undefined}
        live={{ position: null, openPositions: open, digits: 5, runningMinutes: 5 }}
      />,
    );
    const row = within(screen.getByTestId("stats-row"));
    expect(row.getByText("0.00")).toBeInTheDocument();
    expect(row.getByText("2 open")).toBeInTheDocument();
    expect(row.queryByText("Flat")).toBeNull();
    expect(row.getByText("42 closed · 2 open")).toBeInTheDocument();
  });

  it("ip_ac35_ the new labels come in Russian and the values stay as they come", () => {
    localStorage.setItem("bt.lang", "ru");
    render(
      <I18nProvider>
        <KeyStats
          metrics={both}
          trades={undefined}
          live={{ position: null, openPositions: open, digits: 5, runningMinutes: 5 }}
        />
      </I18nProvider>,
    );
    expect(labels("stats-row")).toEqual(
      expect.arrayContaining(["Макс. открытых позиций", "Пиковый риск открытых"]),
    );
    const row = within(screen.getByTestId("stats-row"));
    expect(row.getByText("412.50")).toBeInTheDocument();
    expect(row.getByText("2 открыто")).toBeInTheDocument();
    expect(row.getByText("42 закрыто · 2 открыто")).toBeInTheDocument();
  });

  it("ip_ac58_ip_ac59_ a null open_positions shows a dash, Flat and closed only", () => {
    render(
      <KeyStats
        metrics={METRICS}
        trades={undefined}
        live={{ position: null, openPositions: null, digits: 5, runningMinutes: 5 }}
      />,
    );
    const row = within(screen.getByTestId("stats-row"));
    expect(row.getByText("Flat")).toBeInTheDocument();
    expect(row.getByText("42 closed")).toBeInTheDocument();
  });
});
