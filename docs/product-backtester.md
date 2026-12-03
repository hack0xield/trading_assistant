# Backtester: Product

What project 1, `backtester`, does and for whom. ID prefix: **BTS** (cite as `BTS-1.18`). Stages are in [roadmap-backtester.md](roadmap-backtester.md); terms are in [glossary.md](glossary.md). Items marked **[P]** are proposals added by Claude.

## 1. Requirements

### Why we need it

- **1.1** Know which strategies work before anyone relies on them. Every pattern, alert and stat the assistant shows a trader comes from a backtest result, never from the model.
- **1.2** Test strategies on history: how a strategy would have performed over past years, on chosen instruments and periods.
- **1.3** Test strategies live on a demo account: check that historical results hold in today's market, with no real money at risk.
- **1.4** Let traders ask the assistant for a backtest. **[P]** Also with changed parameters (instrument, period, stop, target).
- **1.5** Supply the assistant's pattern alerts: validated strategies watch live prices and report when a pattern forms.

### What it must do

- **1.6** Run very different strategies, so the founder can keep adding new strategies and strategy types.
- **1.7** Group strategies by type. Each strategy has its own JSON config file, kept in the repo on the server.
- **1.8** Show the results of each run: key stats (trades, win rate, average R, profit factor, max drawdown), the equity curve and the trade list.
- **1.9** Save every run so it can be reopened later and found by strategy, instrument, period or the trader who asked for it.
- **1.10** Reproducible runs: each run records the versions it ran on (engine, strategy, config, data). The same versions always give the same result.
- **1.11** Present every run as a one-page report that opens from a link, with no login. **[P]** Links are long and random, so they can't be guessed.
- **1.12** Anyone with the link can watch a live demo run. Only the admin can start or stop one.
- **1.13** **[P]** Long runs don't hold up the conversation: the assistant says the run has started and reports back when it finishes.
- **1.14** Many agent sessions can use it at the same time, each on behalf of a different trader.
- **1.15** Strategies can use data beyond prices: historical instrument specs (margin, contract size, swaps, commission), the economic calendar and other time series. The admin adds this data from files or from external platforms.
- **1.16** If the requested period starts before the available price history, the requester is warned and the run continues only if they agree. No other price sources are used.
- **1.17** Strategy profit is the main measure. Checking whether a strategy would pass a prop-firm challenge is a future goal for separate tools, skipped for now.

### Strategy tiers

- **1.18** A strategy is **validated** once it has at least one completed historical run. Only validated strategies feed pattern alerts.
- **1.19** Tiers by number of completed runs, so popular strategies stand apart from rare ones:
  - **1.19.1** untested: no runs;
  - **1.19.2** rare: 1 to N runs;
  - **1.19.3** popular: more than N runs.
- **1.20** **[P]** N is set in config, starting at 10. All distinct completed historical runs count, including runs with changed parameters.
- **1.21** The tier is shown in reports, in strategy lists and to the assistant.

### Visibility

- **1.22** At first, every run is visible to every user, whoever requested it. Per-trader privacy may come later.

### Who uses it

- **1.23** The admin (the founder): adds strategies and data, runs backtests, starts and stops live demo runs.
- **1.24** Traders, through the assistant: run backtests and open reports and live-run links.
- **1.25** It works on its own before the assistant exists, so the founder can validate strategies first.

### Limits

- **1.26** Trades only on our single demo account, never on traders' accounts.
- **1.27** Price history comes only from the same demo broker. Instrument specs history may come from external platforms.
- **1.28** Demo accounts may expire after inactivity, and broker symbol names may carry suffixes (e.g. `EURUSD.r`).

