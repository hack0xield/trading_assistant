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
- **1.11** Every run opens in the web UI from its own link, with the run ID in the path and no login. The assistant sends this link.
- **1.12** Live demo runs are started, watched and stopped in the web UI (1.37, 1.39). The assistant can list and watch them and send their links, but never start or stop them.
- **1.13** **[P]** Long runs don't hold up the conversation: the assistant says the run has started and reports back when it finishes.
- **1.14** Many agent sessions can use it at the same time, each on behalf of a different trader.
- **1.15** Strategies can use data beyond prices: historical instrument specs (margin, contract size, swaps, commission), events and other time series. The admin adds this data from files or from external platforms.
- **1.16** If the requested period starts before the available price history, the requester is warned and the run continues only if they agree. No other price sources are used.
- **1.17** Strategy profit is the main measure. Checking whether a strategy would pass a prop-firm challenge is a future goal for separate tools, skipped for now.
- **1.44** Common indicators (e.g. ZigZag) are built once in shared code and reused by every strategy type that needs them. A strategy type sets an indicator's parameters; it never carries its own copy.

### Strategy tiers

- **1.18** A strategy is **validated** once it has at least one completed historical run. Only validated strategies feed pattern alerts.
- **1.19** Tiers by number of completed runs, so popular strategies stand apart from rare ones:
  - **1.19.1** untested: no runs;
  - **1.19.2** rare: 1 to N runs;
  - **1.19.3** popular: more than N runs.
- **1.20** **[P]** N is set in config, starting at 10. All distinct completed historical runs count, including runs with changed parameters.
- **1.21** The tier is shown in the web UI, in strategy lists and to the assistant.

### Visibility

- **1.22** At first, every run is visible to every user, whoever requested it. Per-trader privacy may come later.

### Who uses it

- **1.23** The admin (the founder), for now the only user (BIZ-1.7): adds strategies and data, runs backtests, starts and stops live demo runs, mainly through the web UI.
- **1.24** Traders, through the assistant: run backtests and open run links.
- **1.25** It works on its own before the assistant exists, so the founder can validate strategies first.

### Limits

- **1.26** Trades only on our single demo account, never on traders' accounts.
- **1.27** Price history comes only from the same demo broker. Instrument specs history may come from external platforms.
- **1.28** Demo accounts may expire after inactivity, and broker symbol names may carry suffixes (e.g. `EURUSD.r`).

### Web UI

- **1.29** The web UI is the main way to use `backtester`. The assistant calls the same functions through the API and MCP, and reads run stats from them to show the trader or to back an argument in chat (1.1).
- **1.30** No login for now: everyone who opens the UI can do everything in it (BIZ-1.7).
- **1.31** Navigation: pick a strategy type from a list (e.g. on the left), then one of its runs.
- **1.32** Chart: price over time, with the run's buy and short entries, exits, pending orders (limits, stops) and the strategy's indicators and other elements (levels, zones, markers) it used to make decisions. Which elements exist depends on the strategy type.
- **1.33** Indicator values on the chart are the ones the strategy used to decide. Where the real value for that time turned out different (e.g. it was read from a bar still forming), the chart shows that.
- **1.34** A legend menu next to the chart shows and hides each element, so a crowded chart can be thinned out. Elements sit on the price chart by default.
- **1.35** Tables of what the run did over time: trades, orders and signals, one table each.
- **1.36** Overall run statistics (1.8), with the strategy tier (1.21).
- **1.37** A live run's chart, elements, tables and stats update on their own as it runs, with no page reload. The UI follows common responsive web app patterns (e.g. React).
- **1.38** Control panel: pick a strategy type, start a new backtest, set its parameters grouped by category, each prefilled with its default, press Run and see the result in the viewer.
- **1.39** The same panel starts a live run on the server's demo account (1.26), with parameters picked the same way. The new live run opens in the viewer and updates on its own (1.37).
- **1.40** Save a run's parameters as a named strategy config (1.7), and rerun a run with the same parameters.
- **1.41** Data view: shows the price data available per instrument and timeframe, its range and its gaps. Normal market closures (weekends, holidays, outside trading hours) are not gaps.
- **1.42** The data view also lists the reference data (1.15), such as instrument specs with margin levels, events and other series, with the range each covers. It only shows data: imports stay outside the UI for now.
- **1.43** The viewer works on phones, since traders open run links from chat. The control panel is desktop-first.
- **1.45** The interface is in English and Russian. A switch in the top bar changes the language and the browser remembers it; a first visit follows the browser's language. A run link can name the language, so the assistant opens it in the trader's language (BIZ-2.2.9). Only the interface's own words change: numbers, times, strategy, parameter and instrument names, and the texts that come from the API (errors, warnings) stay as they are.
- **1.46** The viewer shows each run's log beside its tables: the warnings and errors the run met, each with its time, level, source and the trade, order or signal it concerns, filterable by level. A backtest's log holds, for example, data gaps, reference data that starts late and ambiguous same-bar fills. A live run's log also holds rejected and requoted orders, terminal disconnects and reconnects, and restarts, and updates on its own (founder, 2026-12-11).
- **1.47** The admin can delete a run from the run viewer, after a confirmation. The run is gone from every list and its link no longer opens. The assistant can't delete runs (founder, 2026-12-12).

