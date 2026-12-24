# Backtester Roadmap

Stages for project 1, `backtester`. Requirements are in [product-backtester.md](product-backtester.md) (BTS). Common rules, the MT5 constraint and deploy are in [architecture.md](architecture.md) §2, §3 and §6; order and status in [roadmap.md](roadmap.md).

## 1. Stages

### Stage B0: Spikes and preparation

- **B0.1** Run the MT5 terminal headless on a Linux server, under Wine in Docker. Fallback if that fails: a Windows VM.
- **B0.2** Start the terminal and log in to a demo account automatically from a script, with no manual clicks.
- **B0.3** Connect Python to MT5. The official `MetaTrader5` package is Windows-only, so under Wine it needs a bridge (Windows Python inside Wine plus RPC to the Linux side). Pick the approach.
- **B0.4** Prove the basics from Python: read bars and ticks, read account info, open and close an order on demo.
- **B0.5** Check history depth: how many years of M1/M5/H1 data the demo server gives per instrument.
- **B0.6** Minimal MCP server with 2 tools (`get_price`, `account_info`), callable from Claude/OpenClaw.
- **B0.7** Project skeleton and deploy: repo layout, Dockerfile, compose, `deploy.sh` working for `local` and `server`, health endpoint.
- **B0.8** Onion layout in `backtester/src/backtester/` (`domain`, `app`, `adapters`, `entrypoints`) with an import-linter `layers` contract run alongside ruff; a violation fails lint.
- **B0.9** Check the broker's demo account expiry rules, symbol names and server time zone (BTS-1.28).
- **B0.10** Pick the external platform for historical instrument specs, and its export format.

**Done when:** a script on the server logs into a demo account, reads EURUSD bars, places and closes a demo trade; the skeleton deploys to both targets with one command.

### Stage B1: Core backtest engine

#### Market data

- **B1.1** Loader: download bars from MT5, cache them locally (Parquet), reuse the cache and fetch only what's missing. The cache keeps load off the single MT5 instance (BTS-1.27).
- **B1.2** All stored timestamps are UTC. MT5 server time, including its daylight-saving shifts, is converted in one place.
- **B1.3** Symbol map: configs use plain names (`EURUSD`); the map adds the broker's suffixes (BTS-1.28).
- **B1.4** Data quality check per instrument and period: gaps, missing sessions, outlier bars. Its summary is stored with the run.
- **B1.5** Short history: if history starts after the requested start, the run stops with a warning showing the available range. It continues only with explicit confirmation (CLI `--accept-short-history`, API field) (BTS-1.16).
- **B1.6** Cached data is versioned. A run records the data snapshot it read; a re-download that changes stored bars creates a new snapshot.

#### Reference data

- **B1.7** Reference datasets: named, versioned, time-stamped data beyond prices, used by strategies and the simulator. Three kinds (BTS-1.15):
  - **B1.7.1** effective-dated: each value is valid from one date to the next (margin, leverage, contract size, tick value, swaps, commission, trading hours, holidays);
  - **B1.7.2** events: stamped with publication time (e.g. expirations, rollovers);
  - **B1.7.3** series: stamped with the time each value became available (e.g. VIX, DXY, rates).
- **B1.8** Instrument specs come from MT5's current values for every period; no external platform (`B0-data-sources` D-2, BTS-1.27).
- **B1.9** Import: `bt data import <dataset> <file>` (CSV or Parquet), validated against the dataset's schema. Each import creates a new version (BTS-1.15).
- **B1.10** **[P]** Daily snapshot of current MT5 instrument specs into the specs dataset, so specs history builds up on its own from now on.
- **B1.11** A strategy config lists the datasets it needs. The engine gives the strategy only values available at the current bar time (BTS-1.15).
- **B1.12** *Moved to A0.5, 2026-12-08: `assistant` owns the economic calendar (ARCH-5.5).*

#### Strategies

- **B1.13** Strategy interface: one Python class per strategy **type**, with methods for setup, a new-bar hook and a signal → order step. The same class runs in backtest, live and signal modes (BTS-1.6).
- **B1.14** Shared building blocks, so a new type mostly combines existing parts: indicators (e.g. ZigZag), filters (session, news window, volatility), position sizing (fixed lot, % risk), exits (stop loss, take profit, trailing stop, break-even, time stop, partial close) (BTS-1.6, BTS-1.44).
- **B1.15** Multi-timeframe strategies, with data aligned so no bar sees a later bar. *Multi-symbol moved to B5.8, 2026-12-08.*
- **B1.16** Configs: `strategies/<type>/<name>.json`, holding type, instruments, timeframes, period, parameters, risk, sessions, datasets (BTS-1.7).
- **B1.17** Config schema per type, with a category, a description, a default and an allowed range for each parameter (BTS-1.38). Invalid configs fail with a clear error. The schema is exported as JSON Schema for the API and MCP.
- **B1.18** Each strategy type declares a version, bumped when its logic changes.
- **B1.19** `bt new-type <name>` scaffolds the class, schema, example config and golden test. A project skill tells Claude how to add a strategy type.

#### Simulation

- **B1.20** Bar-by-bar runner with order types: market, limit, stop, pending-order expiry, one-cancels-other, scale-in, partial close (BTS-1.2).
- **B1.21** Costs: spread (from bar data or fixed in config), commission, slippage, swaps including the triple-swap day. Costs use the instrument specs valid on the trade date.
- **B1.22** Margin check: an order needing more than free margin is rejected, using the margin valid on that date.
- **B1.23** *Moved to B5.9, 2026-12-09: the first symbols all pay profit in USD (`B1-costs-margin` D-7).*
- **B1.24** Same-bar rule: fills are checked on M1 bars. Where one M1 bar could have filled orders in more than one order (a stop loss and a take profit, an entry and its exit), the worse outcome for the account counts and the trade is flagged as ambiguous. Looking inside an M1 bar comes with tick-level backtests (B5.3). *Changed 2026-12-09 (founder, `B1-execution` D-2): was a per-run choice of `worst_case` or `lower_timeframe`.*
- **B1.25** Deterministic: no wall-clock time; any randomness uses a seed stored with the run.

#### Results and storage

- **B1.26** Results: trade list plus metrics (trades, win rate, average R, profit factor, expectancy, max drawdown, max consecutive losses, worst day, equity curve) (BTS-1.8, BTS-1.17).
- **B1.27** Each run records: broker profile, engine version, strategy type version, code commit, config hash, data snapshot, reference dataset versions, same-bar rule and seed. Re-running with the same record gives the same result (BTS-1.10).
- **B1.28** *Dropped 2026-12-05: the run storage layout is decided when B1 is planned. Runs stay findable by strategy, instrument, period and requester (BTS-1.9).*
- **B1.29** Strategy tier (BTS-1.18–1.20) is computed from the stored runs.
- **B1.30** **[P]** Housekeeping: daily backup of run storage; all runs kept; disk use of runs and cache is watched.

#### CLI and tests

- **B1.31** CLI: `bt run strategies/<type>/<name>.json --from 2022-01-01 --to 2025-12-31`. Prints short-history and data quality warnings (BTS-1.2, BTS-1.25).
- **B1.32** 1–2 real strategy types from the founder, as reference implementations.
- **B1.33** Tests: a golden-result test per strategy type on fixed data; property tests for simulator invariants (final equity equals start plus trade P&L minus costs; no strategy reads data from after the current bar).

#### Chart data

- **B1.34** Each strategy type declares its chart elements: indicators, levels, zones, markers and pending orders, each with a name (BTS-1.32).
- **B1.35** A run records each chart element's value at each bar as the strategy used it to decide. Where the final value for that bar differs, it records both (BTS-1.33).
- **B1.36** A run records its orders (placed, changed, cancelled, filled, expired) and signals as well as its trades (BTS-1.35).

#### Spikes

- **B1.37** ZigZag spike, run while implementing B1.32: define the ZigZag that `margin_zone_e50` needs (its parameters, how the first direction is set, when a new swing starts, how the provisional candidate updates), check it against the founder's charts, and record the definition as a decision in the B1.32 spec. The result becomes the first common indicator (BTS-1.44).

#### Resources

- **B1.38** Run memory warning per deploy target: each target file sets the memory one run may use on its host; `bt run` estimates a run's peak memory from its M1 bars before it loads any and warns, without refusing, when the estimate is above the target's value. Job limits that refuse come with B4.9 (founder, 2026-12-10).

#### Positions

- **B1.39** Independent positions: a run can hold several positions at once, long and short, each with its own stop loss, take profit, tag and trade record; live runs map each one to its own MT5 position. Needed by `atr_zone_e50` revision 2, "Variant D" (founder, 2026-12-17). No engine cap on the number of positions: MT5 has none, so a limit is a strategy's own rule (founder, 2026-12-17).

**Done when:** the founder's first strategy runs from a JSON config on the server and gives reproducible metrics, and the run records every version it ran on.

### Stage B2: Web UI: run viewer and data view

- **B2.1** Web UI served by `backtester`, with no login. Each run opens from its own link with the run ID in the path (BTS-1.11, BTS-1.29, BTS-1.30, BIZ-7.1, BIZ-7.3, BIZ-7.4).
- **B2.2** Run viewer: pick a strategy type, then a run. Price chart with entries, exits, pending orders and the strategy's chart elements (B1.34), plus equity curve and drawdown (BTS-1.8, BTS-1.31, BTS-1.32, BTS-1.33).
- **B2.3** *Moved to B5.5.*
- **B2.4** The chart stays responsive on long runs (e.g. 5 years of M1).
- **B2.5** Stats panel: metrics (B1.26), strategy tier, run versions (B1.27), data quality summary, warnings (BTS-1.21, BTS-1.36).
- **B2.6** Legend menu next to the chart that shows and hides each element (BTS-1.34).
- **B2.7** CLI prints the run link after a run.
- **B2.8** Tables of the run's trades, orders and signals. **[P]** Clicking a row moves the chart to that time (BTS-1.35).
- **B2.9** Data view: price data per instrument and timeframe with its range and gaps, ignoring normal market closures; reference datasets with their versions and ranges. View only (BTS-1.41, BTS-1.42).
- **B2.10** The viewer works on phones; other parts are desktop-first (BTS-1.43).
- **B2.11** The UI reads runs and data through REST endpoints that become part of the B4 API (ARCH-4.7).
- **B2.12** Interface in English and Russian, with a switch in the top bar; a run link can name the language (BTS-1.45).
- **B2.13** Run log in the viewer: each run records the warnings and errors it met, and the viewer shows them in a Log tab, filterable by level (BTS-1.46). Live runs add their order, terminal and restart events with B3.6 and B3.7.
- **B2.14** Delete a run from the run viewer, behind a confirmation; never through MCP (BTS-1.47).

**Done when:** every run opens on the server from its link, on desktop and phone, with its chart, toggleable chart elements, tables and stats, in English and Russian; the data view shows coverage and gaps.

### Stage B3: Live modes

- **B3.1** The same strategy class and config run live in two modes: `--mode live` trades on the demo account; `--mode signal` emits signals and places no orders (BTS-1.3).
- **B3.2** Hard safety check: live mode refuses to start on a non-demo account (BTS-1.26).
- **B3.3** Several strategies can run at once on the demo account; each strategy's orders carry its own ID.
- **B3.4** Live and signal runs are started and stopped from the UI and the CLI, never through the `assistant` MCP access (BTS-1.12, ARCH-5.2).
- **B3.5** Runs survive restarts: run state (strategy, mode, status, started by, start time) is kept in the database. After a restart the runner catches up on missed bars without acting on past signals.
- **B3.6** Live mode handles rejected orders, requotes and terminal reconnects, and logs each one.
- **B3.7** Live run log: signals, orders, fills, P&L.
- **B3.8** A signal holds strategy, strategy version, instrument, timeframe, direction, entry, stop, target, time and a link to the strategy's latest run. Signals are stored in the database and pushed to subscribers (B4.12) (BTS-1.5).
- **B3.9** Live view: a live or signal run opens in the run viewer (B2.2). Its chart, elements, tables and stats update on their own as new bars and events arrive, with no page reload (BTS-1.12, BTS-1.37).
- **B3.10** Drift check: replay the live period through the backtester and compare trade by trade (missed or extra signals, entry price and cost differences). Shown in the live view (BTS-1.3).
- **B3.11** Live launcher in the UI: pick a strategy type and its parameters, start a live or signal run, stop it. API endpoints for this and for live run status and links; MCP gets only the read ones (BTS-1.39, ARCH-5.2).

**Done when:** a strategy started from the UI trades on demo for a week unattended and its live view matches its log; a signal run's signals for that week match a backtest over the same week.

### Stage B4: API and MCP

- **B4.1** REST API (FastAPI): list strategy types and configs with their tiers; start a backtest as an async job; job status; list and filter past runs; results; run link (BTS-1.9, BTS-1.21).
- **B4.2** *Moved to B3.11.*
- **B4.3** Run with overridden parameters (base config plus changes) without editing files. Overrides must stay within each parameter's allowed range (B1.17) (BTS-1.4).
- **B4.4** *Moved to B5.7.*
- **B4.5** MCP server as a thin layer over the same API. Tools carry each strategy type's schema, with parameter descriptions and allowed ranges. Starting and stopping live and signal runs is not exposed (ARCH-5.2).
- **B4.6** Job queue with limits on parallel runs. Jobs and their status are kept in the database, so they survive restarts (BTS-1.13, BTS-1.14).
- **B4.7** Each request carries the trader ID that `assistant` got from the channel; the run records it. All runs are visible to all users (BTS-1.22).
- **B4.8** Run reuse: a request matching an existing run's record (B1.27) returns that run instead of computing it again.
- **B4.9** Limits: parallel jobs, max run size (bars × instruments), timeout. Jobs can be cancelled. Per-user limits come with B5.7.
- **B4.10** Idempotency key on run requests, so a retried call does not start a second job.
- **B4.11** Short history: the API returns a warning with the available range; the caller repeats the request with confirmation (B1.5) (BTS-1.16).
- **B4.12** **[P]** Notifications: a webhook to `assistant` when a job finishes and when a signal fires. The job status endpoint stays as a fallback (BTS-1.13).
- **B4.13** Compact analysis endpoints: metrics and a paged trade list as small JSON, so the assistant quotes numbers without opening the UI (BTS-1.1, BTS-1.29).
- **B4.14** Reference data read endpoints: datasets with their versions and ranges.
- **B4.15** Versioned OpenAPI schema, with contract tests in both projects.
- **B4.16** Backtest launcher in the UI: pick a strategy type, set its parameters by category with defaults, run, see the result in the viewer (BTS-1.23, BTS-1.24, BTS-1.38).
- **B4.17** Save a run's parameters as a named config, and rerun a run with the same parameters, from the UI and the API (BTS-1.40). *Changed 2026-12-10 (founder, `B1-run-store` D-3): `bt rerun` on the CLI comes in B1; B4.17 adds it to the UI and the API.*
- **B4.18** Compare runs: 2 to 10 runs side by side, their key metrics and the config values that differ, so the assistant answers "which is better and why" from results. Deeper comparison stays in B5.5 (BTS-1.1, BTS-1.29) (founder, 2026-12-13).
- **B4.19** Event feed: every event `backtester` sends to `assistant` (a job finished now; trade signals and live run status and problems with B3) is stored, read in order from a cursor and pushed through the B4.12 webhook, so the assistant catches up after downtime and the morning brief reads what happened since the last one (BTS-1.13, BIZ-4.1) (founder, 2026-12-13).

**Done when:** the founder runs a backtest from the UI and sees its result; Claude/OpenClaw can run a backtest through MCP and return the run link; two sessions asking for the same run get one job.

### Stage B6: Refinements

Improvements to finished stages, found in use; each item gets its own spec (founder, 2026-12-12).

- **B6.1** Crowded trade markers and refused orders: a chart bar with several entries of one side shows one marker with their count, a tooltip lists the bar's trades, and the run viewer says how many orders the broker refused and why (BTS-1.32, BTS-1.36). Found on a 5-year M1 run that ran out of margin in August 2021: about 50 trades a day on D1 stacked into columns of arrows.
- **B6.2** Chart jumps: a table row, ‹ or › moves the chart once, to the same zoom wherever it starts, with no empty space for a closed market beside the target (BTS-1.35, BTS-1.32). Found in use: each order-row click zoomed in further, down to 20 M1 bars, and orders at Friday's close showed half an empty chart.
- **B6.3** Table pager on top: the trades, orders and signals tables show the range and ‹ › above the rows as well as below them (BTS-1.35). Found in use: on a long page the founder scrolled to the bottom to turn it.
- **B6.4** Sort by #: clicking the # header of the trades, orders and signals tables flips them between oldest and newest first, so a run can be read from its end (BTS-1.35). Found in use: the latest trades were on the last page only.
- **B6.5** Chart to row: clicking a trade or order marker on the chart opens its tab, turns to its page and highlights its row, the reverse of a row click; on a crowded bar it opens the bar's first trade or order (BTS-1.32, BTS-1.35) (founder, 2026-12-12).
- **B6.6** Dropped jumps keep the view's bars: when a pan, or a wheel zoom followed by ‹ or › within 200 ms, replaces or drops a waiting chart jump, the chart asks for the bars of the view it keeps, as a bar click does since `B6-table-navigation` AC-27, AC-15 (BTS-1.32). Found in review of `B6-table-navigation` (non-goal 3.8): a pan inside the drawn range while a jump waits lets the jump's late load, or a Retry after its failure, draw only the jump's bars under the panned view; a zoom then ‹ › then a bar click brings back the pre-zoom bars (2026-12-12).
- **B6.7** One paint per action: a row click, ‹ ›, Whole run, − or + changes the chart once, onto the bars of the view it shows, the same whichever view it starts from; flipping a table's order never moves the page, and the first flip is as quick as later ones; nothing in between is drawn (BTS-1.32, BTS-1.35) (founder, 2026-12-13). Found in use (`bugs/bugs_2026-12-13.md` 2.1, 4.1): a trade jump redrew on other bars 0.4 s after it landed, and the first flip of a table scrolled the page up by 95 px and back.
- **B6.8** Public access switch: one target-file setting, `PUBLIC_ACCESS`, makes the public address answer every request as the API does locally (`open`), or keeps the read-only allowlist of `B2-run-viewer` D-2 (`read-only`, the default). Found in use: Launch and the other writes worked only through an SSH tunnel (founder, 2026-12-14).
- **B6.9** Config removal: delete a config saved with Save as config… from Launch, through the REST API, together with the runs listed under its name, after a dialog that says how many; repo configs change through git (BTS-1.40, BTS-1.47). Found in use: test saves piled up in Launch (founder, 2026-12-14).

**Done when:** each item is deployed and running on the server.

### Stage B5: Later (brief)

- **B5.1** Parameter sweeps and optimisation.
- **B5.2** Walk-forward and out-of-sample checks.
- **B5.3** Tick-level backtests.
- **B5.4** Monitoring and alerting for the service, including terminal health and demo account expiry.
- **B5.10** Errors and warnings log in the web UI for the whole service: one list of recent errors and warnings from every source (failed runs, MT5 terminal and bridge, data fetches, backups and disk, live order rejects and reconnects), each with time, level, source and a link to its run, filterable to errors only. The service records these events where the API can read them (founder, 2026-12-11).
- **B5.5** Extended analysis: Monte Carlo trade reshuffle, parameter sensitivity, baselines (random entry, buy-and-hold), run-vs-run comparison beyond B4.18 (equity overlay, trade by trade), portfolio view, image cards for chat, notebook export. P&L and win rate by hour, weekday, session and direction moved to B5.11 (founder, 2026-12-22).
- **B5.11** Trade breakdown: P&L and win rate of a run's trades by entry hour, weekday, trading session and direction, in the run viewer and through the API and MCP (BTS-1.8, BTS-1.29) (founder, 2026-12-22).
- **B5.6** Prop-challenge check: whether a strategy would pass a given firm's challenge rules. Skipped for now (BTS-1.17).
- **B5.7** Login for more users: `user` and `admin` roles, per-user limits and per-user run visibility (BTS-1.22, ARCH-7.1).
- **B5.8** Multi-symbol strategies: several instruments in one run on one account, with data aligned so no bar sees a later bar. Moved from B1.15 (founder, 2026-12-08): no known strategy needs it yet (`B1-strategy-sdk` D-1).
- **B5.9** P&L is converted to the account currency at the historical rate of the conversion pair. Moved from B1.23 (founder, 2026-12-09): EURUSD, GBPUSD and XAUUSD pay profit in USD, and crosses need a second symbol's bars (`B1-costs-margin` D-7).

## 2. Order of work

```
B0 ─► B1 ─► B2 ─► B4 ─► B3 ─► B6 ─► B5 ...
```

- **2.1** B4 (API and MCP) unblocks `assistant` stage A1. It comes before B3, so the UI can start backtests before live modes exist. See [roadmap.md](roadmap.md) §6.
- **2.2** B3 signal mode plus B4.12 unblock pattern alerts in `assistant` (A4.1).
- **2.3** A B6 item may be taken up any time after the stage it refines is done.
