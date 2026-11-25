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
- **1.9** Save every run so it can be reopened later and found by strategy, instrument, period or the trader who asked for it. The same strategy on the same data always gives the same result.
- **1.10** Present every run as a one-page report that opens from a link, with no login. **[P]** Links are long and random, so they can't be guessed.
- **1.11** Anyone with the link can watch a live demo run. Only the admin can start or stop one.
- **1.12** **[P]** Long runs don't hold up the conversation: the assistant says the run has started and reports back when it finishes.

### Who uses it

- **1.13** The admin (the founder): adds strategies, runs backtests, starts and stops live demo runs.
- **1.14** Traders, through the assistant: run backtests and open reports and live-run links.
- **1.15** It works on its own before the assistant exists, so the founder can validate strategies first.

### Limits

- **1.16** Trades only on our single demo account, never on traders' accounts.
- **1.17** Historical data comes from the same demo broker.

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

**Done when:** a script on the server logs into a demo account, reads EURUSD bars, places and closes a demo trade; the skeleton deploys to both targets with one command.

### Stage B1: Core backtest engine

- **B1.1** Market data loader: download bars from MT5, cache them locally (Parquet), reuse the cache. The cache keeps load off the single MT5 instance.
- **B1.2** Strategy interface: one Python class per strategy **type**, with methods for setup, a new-bar hook and a signal → order step.
- **B1.3** Strategy configs: `strategies/<type>/<name>.json`, holding type, instruments, timeframe, period, parameters, risk, sessions.
- **B1.4** Config schema per type; invalid configs fail with a clear error.
- **B1.5** Backtest runner: bar-by-bar simulation, with orders, stop loss/take profit, spread and commission.
- **B1.6** Results: trade list plus metrics (trades, win rate, average R, profit factor, expectancy, max drawdown, equity curve).
- **B1.7** Run storage is a hybrid:
  - **B1.7.1** SQLite database: one row per run (ID, strategy, instruments, period, requester, status, summary metrics, path to files). It is the only way to list and filter runs.
  - **B1.7.2** Files under `runs/<run_id>/`: config snapshot, trade list, equity curve. Written once, never changed.
  - **B1.7.3** Schema migrations are versioned in the repo and run automatically on start.
- **B1.8** CLI: `bt run strategies/<type>/<name>.json --from 2022-01-01 --to 2025-12-31`.
- **B1.9** 1–2 real strategy types from the founder, as reference implementations.
- **B1.10** Tests: a golden-result test per strategy type on fixed data.

**Done when:** the founder's first strategy runs from a JSON config on the server and gives reproducible metrics.

### Stage B2: HTML reports

- **B2.1** One self-contained HTML page per run, with all its data embedded.
- **B2.2** Content: price chart with entries and exits, equity curve, drawdown, metrics table, trade list.
- **B2.3** Built-in web server serves reports at `/r/<random_id>`, with long unguessable IDs. The database maps each report ID to its run.
- **B2.4** CLI prints the report URL after a run.

**Done when:** every run produces a link that opens in a browser from anywhere.

### Stage B3: Live demo mode

- **B3.1** The same strategy class and config run live on the single demo account (`--mode live`).
- **B3.2** Hard safety check: live mode refuses to start on a non-demo account.
- **B3.3** Several strategies can run at once on the demo account; each strategy's orders carry its own ID.
- **B3.4** Start and stop of live runs: **admin only**.
- **B3.5** Runs survive restarts: live-run state (strategy, status, started by, start time) is kept in the database.
- **B3.6** Live run log: signals, orders, fills, P&L.
- **B3.7** Live run view: **open to everyone with the link**. Same format as backtest reports, refreshed periodically.

**Done when:** a strategy trades on demo for a week unattended and its report matches its log.

### Stage B4: API and MCP

- **B4.1** REST API (FastAPI): list strategy types and configs; start a backtest as an async job; job status; list and filter past runs; results; report link; status and view links of live runs.
- **B4.2** Admin-only endpoints: start and stop live runs.
- **B4.3** Run with overridden parameters (base config plus changes) without editing files.
- **B4.4** API keys with two roles, `user` and `admin`, stored hashed in the database.
- **B4.5** MCP server as a thin layer over the same API. Admin tools are not exposed to the agents' MCP access.
- **B4.6** Job queue with limits on parallel runs. Jobs and their status are kept in the database, so they survive restarts.

**Done when:** Claude/OpenClaw can run a backtest through MCP and return the report link.

### Stage B5: Later (brief)

- **B5.1** Signal-only mode: strategy runs live, emits signals, does not trade. This becomes the source for pattern alerts in `agents`.
- **B5.2** Parameter sweeps and optimisation.
- **B5.3** Walk-forward and out-of-sample checks.
- **B5.4** Tick-level backtests.
- **B5.5** Monitoring and alerting for the service.

## 3. Order of work

```
B0 ─► B1 ─► B2 ─► B3 ─► B4 ─► B5 ...
```

- **3.1** B4 (API and MCP) unblocks `agents` stage A1. See [dev-plan.md](dev-plan.md) §6.
