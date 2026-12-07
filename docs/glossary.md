# Glossary

Terms used across docs, specs and code. Code names follow these terms.

## People

- **Trader**: a prop-firm trader who uses the assistant. Each trader's accounts, rules and memory are private (BIZ-1.2).
- **Admin**: the founder, for now the only user (BIZ-1.7). Adds strategies and data, runs backtests, starts and stops live runs (BTS-1.23).
- **Requester**: the trader or admin a run was started for. Every run records it (B4.7).

## Trading

- **Prop firm**: a firm that funds traders who pass its challenge.
- **Challenge rules**: per-account limits set by the prop firm: daily drawdown, max drawdown, profit target, news restrictions (BIZ-2.4).
- **Investor password**: read-only MT5 access to a trader's account. Never used to place orders (BIZ-1.4).
- **Demo account**: our single MT5 demo account. Used for live runs and as the price history source (ARCH-3).
- **Broker profile**: the settings of one broker, in `backtester/brokers/<id>.json`: its MT5 server, server time rule, symbol names and demo expiry rule. Each MT5 account (login, server) is stored with its profile, so `bt run` finds it without the terminal; a new account gets the profile whose MT5 server matches. Every run records it (B0-mt5-bridge D-3, B1-walking-skeleton D-3, B1.27).

## Strategies and runs

- **Strategy type**: one Python class with a config schema and a version. The same class runs in every mode (B1.13, B1.17, B1.18).
- **Strategy**: one named JSON config of a strategy type, at `strategies/<type>/<name>.json`. Saved from the UI or written by hand (B1.16, BTS-1.40).
- **Run**: one execution of a strategy. Kinds: historical run, live run, signal run.
- **Historical run** (backtest): a run on cached past price data.
- **Live run**: a run that trades on the demo account (B3.1).
- **Signal run**: a live run that emits signals and places no orders (B3.1).
- **Signal**: a pattern found by a signal run: strategy, instrument, timeframe, direction, entry, stop, target, time (B3.8).
- **Run record**: the versions a run ran on: broker profile, engine, strategy type, code commit, config hash, data snapshot, reference datasets, same-bar rule, seed (B1.27).
- **Run period**: the range of a historical run, in broker trading days (broker server time), so the same request picks the same bars whoever sends it. Shown in broker time and the person's local time together (B1-walking-skeleton D-2).
- **Data snapshot**: a version of the cached price data. A re-download that changes stored bars creates a new one (B1.6).
- **Reference dataset**: named, versioned data beyond prices: instrument specs history, economic calendar, other series (B1.7).
- **Validated**: a strategy with at least one completed historical run. Only validated strategies feed pattern alerts (BTS-1.18).
- **Tier**: untested, rare or popular, by number of completed runs (BTS-1.19).
- **Chart element**: something a strategy type draws on the run chart: an indicator, level, zone, marker or pending order (B1.34).

## Outputs

- **Web UI**: the `backtester` website: run viewer, control panel and data view (BTS-1.29).
- **Run link**: a web UI link that opens one run, with its run ID in the path (BTS-1.11).
- **Live view**: the run viewer showing a live or signal run, updating on its own while it runs (B3.9).
- **Pattern alert**: a message to a trader when a validated pattern forms, with its backtest stats (BIZ §3).
- **Morning brief**: the daily message with key events, holidays and expected volatility (BIZ-4.1).
- **Discipline flag**: a detected behaviour such as revenge entry, overtrading or no stop loss (BIZ-5.3).
- **Challenge guard**: a warning as an account nears its drawdown limits (BIZ-5.4).
