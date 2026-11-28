# Backtester Plan

Plan for project 1, `backtester`. Common rules, the MT5 constraint and deploy are in [dev-plan.md](dev-plan.md) §2–3.

## 1. Business requirements

### Why we need it

- **1.1** Know which strategies work before anyone relies on them. Every pattern, alert and stat the assistant shows a trader comes from a backtest result, never from the model.
- **1.2** Test strategies on history: how a strategy would have performed over past years, on chosen instruments and periods.
- **1.3** Test strategies live on a demo account: check that historical results hold in today's market, with no real money at risk.
- **1.4** Let traders ask the assistant for a backtest. **[P]** Also with changed parameters (instrument, period, stop, target).
- **1.5** Supply the assistant's pattern alerts: validated strategies watch live prices and report when a pattern forms.

### What it must do

- **1.6** Run very different strategies, so the founder can keep adding new strategies and strategy types.
- **1.7** Group strategies by type. Each strategy has its own config file, kept on the server.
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

## 2. Stages

### Stage B0: Spikes and preparation

- **B0.1** Run the MT5 terminal headless on a Linux server, under Wine in Docker. Fallback if that fails: a Windows VM.
- **B0.2** Start the terminal and log in to a demo account automatically from a script, with no manual clicks.
- **B0.3** Connect Python to MT5. The official `MetaTrader5` package is Windows-only, so under Wine it needs a bridge (Windows Python inside Wine plus RPC to the Linux side). Pick the approach.
- **B0.4** Prove the basics from Python: read bars and ticks, read account info, open and close an order on demo.
- **B0.5** Check history depth: how many years of M1/M5/H1 data the demo server gives per instrument.
- **B0.6** Minimal MCP server with 2 tools (`get_price`, `account_info`), callable from Claude/OpenClaw.
- **B0.7** Project skeleton and deploy: repo layout, Dockerfile, compose, `deploy.sh` working for `local` and `server`, health endpoint.
- **B0.8** **[P]** Onion layout in `backtester/src/backtester/` (`domain`, `app`, `adapters`, `entrypoints`) with an import-linter `layers` contract run alongside ruff; a violation fails lint.
- **B0.9** Check the broker's demo account expiry rules, symbol names and server time zone.
- **B0.10** Pick the external platform for historical instrument specs, and its export format.

**Done when:** a script on the server logs into a demo account, reads EURUSD bars, places and closes a demo trade; the skeleton deploys to both targets with one command.

### Stage B1: Core backtest engine

#### Market data

- **B1.1** Loader: download bars from MT5, cache them locally (Parquet), reuse the cache and fetch only what's missing. The cache keeps load off the single MT5 instance.
- **B1.2** All stored timestamps are UTC. MT5 server time, including its daylight-saving shifts, is converted in one place.
- **B1.3** Symbol map: configs use plain names (`EURUSD`); the map adds the broker's suffixes.
- **B1.4** Data quality check per instrument and period: gaps, missing sessions, outlier bars. Its summary is stored with the run.
- **B1.5** Short history: if history starts after the requested start, the run stops with a warning showing the available range. It continues only with explicit confirmation (CLI `--accept-short-history`, API field).
- **B1.6** Cached data is versioned. A run records the data snapshot it read; a re-download that changes stored bars creates a new snapshot.

#### Reference data

- **B1.7** Reference datasets: named, versioned, time-stamped data beyond prices, used by strategies and the simulator. Three kinds:
  - **B1.7.1** effective-dated: each value is valid from one date to the next (margin, leverage, contract size, tick value, swaps, commission, trading hours, holidays);
  - **B1.7.2** events: stamped with publication time (economic calendar with actual and forecast, expirations, rollovers);
  - **B1.7.3** series: stamped with the time each value became available (e.g. VIX, DXY, rates).
- **B1.8** Instrument specs history is an effective-dated dataset imported from the platform picked in B0.10.
- **B1.9** Import: `bt data import <dataset> <file>` (CSV or Parquet), validated against the dataset's schema. Each import creates a new version.
- **B1.10** **[P]** Daily snapshot of current MT5 instrument specs into the specs dataset, so specs history builds up on its own from now on.
- **B1.11** A strategy config lists the datasets it needs. The engine gives the strategy only values available at the current bar time.
- **B1.12** The economic calendar dataset is owned by `backtester` and served to `agents` through the API (B4.14).

#### Strategies

- **B1.13** Strategy interface: one Python class per strategy **type**, with methods for setup, a new-bar hook and a signal → order step. The same class runs in backtest, live and signal modes.
- **B1.14** Shared building blocks, so a new type mostly combines existing parts: indicators, filters (session, news window, volatility), position sizing (fixed lot, % risk), exits (stop loss, take profit, trailing stop, break-even, time stop, partial close).
- **B1.15** Multi-timeframe and multi-symbol strategies, with data aligned so no bar sees a later bar.
- **B1.16** Configs: `strategies/<type>/<name>.json`, holding type, instruments, timeframes, period, parameters, risk, sessions, datasets.
- **B1.17** Config schema per type, with a description and an allowed range for each parameter. Invalid configs fail with a clear error. The schema is exported as JSON Schema for the API and MCP.
- **B1.18** Each strategy type declares a version, bumped when its logic changes.
- **B1.19** `bt new-type <name>` scaffolds the class, schema, example config and golden test. A project skill tells Claude how to add a strategy type.

#### Simulation

- **B1.20** Bar-by-bar runner with order types: market, limit, stop, pending-order expiry, one-cancels-other, scale-in, partial close.
- **B1.21** Costs: spread (from bar data or fixed in config), commission, slippage, swaps including the triple-swap day. Costs use the instrument specs valid on the trade date.
- **B1.22** Margin check: an order needing more than free margin is rejected, using the margin valid on that date.
- **B1.23** P&L is converted to the account currency at the historical rate of the conversion pair.
- **B1.24** Stop loss and take profit hit in the same bar: set per run. Options are `worst_case` (stop loss first) and `lower_timeframe` (look inside the bar on M1). **[P]** Default `worst_case`.
- **B1.25** Deterministic: no wall-clock time; any randomness uses a seed stored with the run.

#### Results and storage

- **B1.26** Results: trade list plus metrics (trades, win rate, average R, profit factor, expectancy, max drawdown, max consecutive losses, worst day, equity curve).
- **B1.27** Each run records: engine version, strategy type version, code commit, config hash, data snapshot, reference dataset versions, same-bar rule and seed. Re-running with the same record gives the same result.
- **B1.28** Run storage is a hybrid:
  - **B1.28.1** SQLite database: one row per run (ID, strategy, instruments, period, requester, status, versions from B1.27, summary metrics, path to files). It is the only way to list and filter runs.
  - **B1.28.2** Files under `runs/<run_id>/`: config snapshot, trade list, equity curve, data quality summary. Written once, never changed.
  - **B1.28.3** Schema migrations are versioned in the repo and run automatically on start.
- **B1.29** Strategy tier (1.18–1.20) is computed from the run table.
- **B1.30** **[P]** Housekeeping: daily SQLite backup; all runs kept; disk use of runs and cache is watched.

#### CLI and tests

- **B1.31** CLI: `bt run strategies/<type>/<name>.json --from 2022-01-01 --to 2025-12-31`. Prints short-history and data quality warnings.
- **B1.32** 1–2 real strategy types from the founder, as reference implementations.
- **B1.33** Tests: a golden-result test per strategy type on fixed data; property tests for simulator invariants (final equity equals start plus trade P&L minus costs; no strategy reads data from after the current bar).

**Done when:** the founder's first strategy runs from a JSON config on the server and gives reproducible metrics, and the run records every version it ran on.

### Stage B2: HTML reports

- **B2.1** One self-contained HTML page per run, with all its data embedded.
- **B2.2** Content: price chart with entries and exits, equity curve, drawdown, metrics table, trade list.
- **B2.3** Breakdowns: P&L and win rate by hour, weekday, session and direction.
- **B2.4** Price data is downsampled over the full period, with full detail only around trades, so the page stays small.
- **B2.5** Footer: strategy tier, run versions (B1.27), data quality summary, warnings.
- **B2.6** Built-in web server serves reports at `/r/<random_id>`, with long unguessable IDs. The database maps each report ID to its run.
- **B2.7** CLI prints the report URL after a run.

**Done when:** every run produces a link that opens in a browser from anywhere.

### Stage B3: Live modes

- **B3.1** The same strategy class and config run live in two modes: `--mode live` trades on the demo account; `--mode signal` emits signals and places no orders.
- **B3.2** Hard safety check: live mode refuses to start on a non-demo account.
- **B3.3** Several strategies can run at once on the demo account; each strategy's orders carry its own ID.
- **B3.4** Start and stop of live and signal runs: **admin only**.
- **B3.5** Runs survive restarts: run state (strategy, mode, status, started by, start time) is kept in the database. After a restart the runner catches up on missed bars without acting on past signals.
- **B3.6** Live mode handles rejected orders, requotes and terminal reconnects, and logs each one.
- **B3.7** Live run log: signals, orders, fills, P&L.
- **B3.8** A signal holds strategy, strategy version, instrument, timeframe, direction, entry, stop, target, time and a link to the strategy's latest report. Signals are stored in the database and pushed to subscribers (B4.12).
- **B3.9** Live run view: **open to everyone with the link**. Same format as backtest reports. **[P]** The server regenerates the page every few minutes and the page reloads itself.
- **B3.10** Drift check: replay the live period through the backtester and compare trade by trade (missed or extra signals, entry price and cost differences). Shown in the live view.

**Done when:** a strategy trades on demo for a week unattended and its report matches its log; a signal run's signals for that week match a backtest over the same week.

### Stage B4: API and MCP

- **B4.1** REST API (FastAPI): list strategy types and configs with their tiers; start a backtest as an async job; job status; list and filter past runs; results; report link; status and view links of live and signal runs.
- **B4.2** Admin-only endpoints: start and stop live and signal runs; import reference data.
- **B4.3** Run with overridden parameters (base config plus changes) without editing files. Overrides must stay within each parameter's allowed range (B1.17).
- **B4.4** API keys with two roles, `user` and `admin`, stored hashed in the database.
- **B4.5** MCP server as a thin layer over the same API. Tools carry each strategy type's schema, with parameter descriptions and allowed ranges. Admin tools are not exposed to the agents' MCP access.
- **B4.6** Job queue with limits on parallel runs. Jobs and their status are kept in the database, so they survive restarts.
- **B4.7** Each request carries the trader ID that `agents` got from the channel; the run records it. All runs are visible to all users (1.22).
- **B4.8** Run reuse: a request matching an existing run's record (B1.27) returns that run instead of computing it again.
- **B4.9** Limits per API key: parallel jobs, jobs per day, max run size (bars × instruments), timeout. Jobs can be cancelled.
- **B4.10** Idempotency key on run requests, so a retried call does not start a second job.
- **B4.11** Short history: the API returns a warning with the available range; the caller repeats the request with confirmation (B1.5).
- **B4.12** **[P]** Notifications: a webhook to `agents` when a job finishes and when a signal fires. The job status endpoint stays as a fallback.
- **B4.13** Compact analysis endpoints: metrics, breakdowns (B2.3) and a paged trade list as small JSON, so the assistant quotes numbers without reading reports.
- **B4.14** Reference data read endpoints, starting with the economic calendar for `agents`.
- **B4.15** Versioned OpenAPI schema, with contract tests in both projects.

**Done when:** Claude/OpenClaw can run a backtest through MCP and return the report link; two sessions asking for the same run get one job.

### Stage B5: Later (brief)

- **B5.1** Parameter sweeps and optimisation.
- **B5.2** Walk-forward and out-of-sample checks.
- **B5.3** Tick-level backtests.
- **B5.4** Monitoring and alerting for the service, including terminal health and demo account expiry.
- **B5.5** Extended analysis: Monte Carlo trade reshuffle, parameter sensitivity, baselines (random entry, buy-and-hold), run-vs-run comparison, portfolio view, image cards for chat, notebook export.
- **B5.6** Prop-challenge check: whether a strategy would pass a given firm's challenge rules. Skipped for now.

## 3. Order of work

```
B0 ─► B1 ─► B2 ─► B3 ─► B4 ─► B5 ...
```

- **3.1** B4 (API and MCP) unblocks `agents` stage A1. See [dev-plan.md](dev-plan.md) §6.
- **3.2** B3 signal mode plus B4.12 unblock pattern alerts in `agents` (A4.1).
