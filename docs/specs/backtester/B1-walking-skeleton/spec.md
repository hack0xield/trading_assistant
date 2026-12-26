# B1: Walking skeleton: cached bars to a stored run, deployed

- Status: done
- Stage: `B1.25` — Done when: "the founder's first strategy runs from a JSON config on the server and gives reproducible metrics, and the run records every version it ran on."
- Supersedes: `backtester/main-spec` D-12 and D-10 in part (D-1, D-6); `B0-mt5-bridge` D-3 in part: how `bt run` picks the broker profile (D-3)
- Changed later: B1-minimal-chart (2026-12-07, after this spec was done): AC-34, AC-39
- Changed later: B1-reference-data (2026-12-08, after this spec was done): D-4
- Changed later: B1-market-data (2026-12-08, after this spec was done): AC-17, D-7
- Changed later: B1-execution (2026-12-09, after this spec was done): AC-27, AC-34, AC-36, AC-39
- Changed later: B1-strategy-sdk (2026-12-08, after this spec was done): 3.2, AC-2
- Changed later: B1-costs-margin (2026-12-09, after this spec was done): 3.4, AC-30, AC-36, AC-37, AC-39, D-5
- Changed later: B1-independent-positions (2026-12-17, after this spec was done): AC-28
- Changed later: server upgrade (founder, 2026-12-26, after this spec was done): 3.12

## 1. Problem and motivation

- 1.1 B0 is deployed, but nothing runs a strategy yet. Each B1 block (market data, strategy SDK, execution, costs, run store) would otherwise be built alone, and the problems between them would show up late: bridge, cache, storage, volumes, deploy. `backtester/main-spec` D-3 builds one thin path end to end first, then widens each part.
- 1.2 The admin (the founder) needs to run a strategy from a JSON config on the server and get the same result every time (B1.25, BTS-1.10). Later blocks replace each part of this path without changing its shape.
- 1.3 Every person-facing time is shown in Kyiv time today (`backtester/main-spec` D-12). That is wrong for traders in other time zones (BIZ-2.2.5) and for the founder on another machine. `bt run` is the first command that prints run times, so the rule changes here (D-1).
- 1.4 Every `bt` command finds the broker profile by asking the terminal for its account. A run whose bars are all cached should not need the terminal (ARCH-3.6), and there is exactly one account per target (ARCH-3.2) (D-3).

## 2. Goals

- 2.1 `bt run <config> --from <day> --to <day> [--seed <n>]`: read the bars of one symbol and timeframe from the Parquet cache, fetching from MT5 only what the cache lacks. Then run the strategy on them with market orders and a fixed spread, store the run in `runs/<run_id>/` and print its summary. This starts B1.1, B1.13, B1.20, B1.26 and B1.31. Their owner blocks finish them (`backtester/main-spec` 1.2).
- 2.2 The sample strategy type `sample_ma_cross` with one committed config. Engine tests, `bt new-type` (B1.19) and the UI use it too (D-6).
- 2.3 Determinism by construction: the core reads no clock and no global randomness, and a stored seed drives any randomness (B1.25, D-8).
- 2.4 SQLite, first used here, holds the MT5 accounts with their broker profiles and the instrument data read from MT5 (D-3, D-4).
- 2.5 Person-facing times in the person's local time zone, with an explicit label. Every `bt` command and `status.sh` changes to this. A run period is shown in both local and broker time (D-1, D-2).
- 2.6 `./bt.sh <target> …`: runs `bt` on a target with the caller's time zone.
- 2.7 Deployed: the sample run works on the server, and its second run makes no MT5 request (AC-46, AC-47).

## 3. Non-goals

- 3.1 `B1.1` in full, `B1.2`–`B1.6` — data snapshots, the M1-first rule (`backtester/main-spec` D-13), the symbol map beyond the broker profile, data quality, the short-history stop and `--accept-short-history` belong to `B1-market-data`. Here a run uses the bars that exist and prints the first and last one (6.2).
- 3.2 `B1.13`, `B1.15`–`B1.18`, `B1.34`, `B1.35` — the final strategy interface, multi-timeframe and multi-symbol runs, the final config format and JSON Schema export, type versions and chart elements belong to `B1-strategy-sdk`. The config format of AC-2 is replaced there. *Changed after this spec was done, by B1-strategy-sdk 3.1 (D-1), 2026-12-08: multi-symbol runs moved to B5.8.*
- 3.3 `B1.20`, `B1.24`, `B1.36` — order types other than market, the same-bar rule, M1 execution and order records belong to `B1-execution`.
- 3.4 `B1.21`–`B1.23` — commission, slippage, swaps, the bar spread, margin and conversion to USD for a symbol that pays profit in another currency belong to `B1-costs-margin` (AC-15). *Changed after this spec was done, by B1-costs-margin D-7, 2026-12-09: `B1.23`, conversion for a symbol that pays profit in another currency, moved to `B5.9`; AC-15 stays.*
- 3.5 `B1.26`, `B1.27`, `B1.29`, `B1.30` — the full metric set, the full run record with data snapshot and dataset versions, the SQLite run index, tiers and backups belong to `B1-run-store`.
- 3.6 `B1.8`, `B1.10` — the instrument specs dataset with versions belongs to `B1-reference-data`. It replaces the instrument data table of D-4.
- 3.7 `B2.7` — the run link belongs to `B1-minimal-chart`, which also mounts the `runs` volume in `api`.
- 3.8 The UI side of D-1 and D-2 (a local-time indicator, a period picker that shows local and broker time and converts as you type) — the UI specs (`B1-minimal-chart`, `B4-launcher`) build it by `backtester/main-spec` 4.7.5.
- 3.9 Requester on runs (B4.7), jobs and the `worker` service (B4.6) — `bt run` runs in the `app` container until B4.
- 3.10 The run time target of `backtester/main-spec` 4.5.6 — measured by `B1-execution`.
- 3.11 How `bt mt5 smoke`, `info` and `depth` pick the broker profile — unchanged (`B0-mt5-bridge` D-3). Only their time format changes (AC-40).
- 3.12 Runs of M1 over many years on the server — the server has 3.3 GiB of memory until it is resized before `B1-market-data` (`B0-deploy-skeleton` 3.9). *Changed after this spec was done, by the server upgrade (founder, 2026-12-26): the server has 8192 MB (`B0-deploy-skeleton` 1.4).*

## 4. User stories

- 4.1 As the admin, I run `./bt.sh server run strategies/sample_ma_cross/eurusd_h1.json --from 2025-01-01 --to 2025-12-31` from my laptop and see the trades, win rate, net result in points and USD and max drawdown, with times in my laptop's time zone. Running it again gives the same numbers without touching MT5.

## 5. Acceptance criteria

### `bt run` and its config

- **AC-1** WHEN `bt run <config> --from <day> --to <day> [--seed <n>]` runs with a valid config and the period holds bars, `bt run` shall run the strategy on those bars, write `runs/<run_id>/`, print the summary of AC-39 and exit 0. (covers `BTS-1.2`, `BTS-1.7`)
- **AC-2** The `bt run` config shall be a JSON object with exactly the keys `type` (a strategy type id), `symbol` (a plain symbol of the broker profile), `timeframe` (`M1`, `M5`, `M15`, `M30`, `H1`, `H4` or `D1`), `volume` (lots, above 0, default 1.0 **[P]**), `spread_points` (an integer of at least 0) and `params` (the type's parameters, each with its default). (covers `BTS-1.7`) *Changed after this spec was done, by B1-strategy-sdk AC-1 (D-5), 2026-12-08: the config holds `instruments`, `timeframes`, `costs.spread_points`, `params` and optional `risk.volume`, `period` and `datasets`; the flat keys are refused.*
- **AC-3** IF the config file is missing, is not valid JSON, or fails its schema (an unknown or missing key, a wrong type, a value out of range), THEN `bt run` shall exit 1 with one line naming the file and the field, and make no bridge request. (covers `BTS-1.7`)
- **AC-4** IF the config's `type` is not a known strategy type, THEN `bt run` shall exit 1 with `unknown strategy type: <type>`. (covers `BTS-1.7`)
- **AC-5** IF the config's `symbol` is not a plain symbol of the account's broker profile, THEN `bt run` shall exit 1 with `<symbol> is not in broker profile <id>`. (covers `BTS-1.28`)
- **AC-6** IF `--from` is after `--to`, or either is not a `YYYY-MM-DD` date, THEN `bt run` shall exit 1 with `--from is after --to` or `bad date: <value>`, and make no bridge request. (covers `BTS-1.2`)
- **AC-7** IF the period holds no bars, THEN `bt run` shall exit 1 with `no bars for <symbol> <timeframe> from <from> to <to>` and write no run folder. (covers `BTS-1.2`)
- **AC-8** IF the strategy raises an error, THEN `bt run` shall exit 1 with `strategy <type> failed at <bar time>: <error>` and write no run folder. (covers `BTS-1.2`)

### Account and broker profile

- **AC-9** IF `MT5_LOGIN` or `MT5_SERVER` is not set in the environment of `bt run`, THEN `bt run` shall exit 1 with `MT5_LOGIN and MT5_SERVER must be set`. (covers `ARCH-3.10`)
- **AC-10** WHEN the MT5 accounts table holds the account `MT5_LOGIN` on `MT5_SERVER`, `bt run` shall use the broker profile stored for it and make no bridge request to find it (D-3). (covers `ARCH-3.10`)
- **AC-11** WHEN the MT5 accounts table does not hold that account, `bt run` shall pick the broker profile whose `mt5_server` equals `MT5_SERVER` and store the login, the server, the profile id and the time it was added (UTC) (D-3). (covers `ARCH-3.10`)
- **AC-12** IF no broker profile's `mt5_server` equals `MT5_SERVER`, or the profile stored for the account has no file in `brokers/`, THEN `bt run` shall exit 1 with `no broker profile for server <server>` or `broker profile <id> of account <login> on <server> not found`. (covers `ARCH-3.10`)
- **AC-13** IF the account the bridge reports differs in login or server from `MT5_LOGIN` and `MT5_SERVER`, THEN `bt run` shall exit 1 with `the terminal is logged in to <login> on <server>, not <MT5_LOGIN> on <MT5_SERVER>`, with the values of both variables, before it requests any bars or symbol data (D-3). (covers `ARCH-3.10`)

### Instrument data

- **AC-14** WHEN `bt run` needs a symbol whose instrument data for the broker profile is not in SQLite, `bt run` shall read its digits, contract size and profit currency through the bridge's `symbols` operation once, and store them with the time they were read (UTC) (D-4). (covers `ARCH-3.6`)
- **AC-15** IF the symbol's profit currency is not USD, THEN `bt run` shall exit 1 with `<symbol> pays profit in <currency>; only USD is supported yet` (D-5). (covers `BTS-1.8`)
- **AC-16** WHEN the bridge answers `symbols` for a known symbol, the bridge shall also return its `contract_size` and `currency_profit`, besides the fields it returns today. (covers `ARCH-3.9`)

### Price cache

- **AC-17** WHEN the run's period touches an ended cache period (a calendar month in UTC for M1, a calendar year in UTC for other timeframes **[P]**) that is not in the cache, `bt run` shall request its bars from the bridge once and store them in the cache under the broker profile, symbol and timeframe (D-7). (covers `ARCH-3.6`, `BTS-1.27`) *Changed after this spec was done, by B1-market-data AC-1, AC-6 (D-1, D-3), 2026-12-08: only M1 months are cached and fetched; timeframes above M1 are built from M1.*
- **AC-18** WHEN the run's period touches a cache period that has not ended, `bt run` shall request its bars from the bridge on every run and store none of them (D-7). (covers `ARCH-3.6`)
- **AC-19** IF the bridge returns no bars for a cache period, THEN `bt run` shall store nothing for that period. (covers `ARCH-3.6`)
- **AC-20** WHEN the account, the symbol's instrument data and every cache period the run touches are already stored, and every one of those periods has ended, `bt run` shall make no request to the bridge. (covers `ARCH-3.6`, `ARCH-3.1`)
- **AC-21** IF `bt run` stops while it writes a cache file, THEN the cache shall hold either the whole file or no file for that period. (covers `ARCH-3.6`)
- **AC-22** WHEN `bt run` requests a cache period from the bridge, it shall print `fetched <symbol> <timeframe> <period>: <n> bars` to stderr. (covers `ARCH-3.6`)

### Engine and the sample strategy

- **AC-23** WHEN the engine hands bar `i` to the strategy, the strategy shall be able to read bars `0`…`i` only, never a later bar (`backtester/main-spec` D-4). (covers `ARCH-7.5`)
- **AC-24** WHEN the strategy places a market order on bar `i`, the engine shall fill it at the open of bar `i+1`: a buy at the bid open plus `spread_points` points, a sell at the bid open. A point is 10^-digits. (covers `BTS-1.2`)
- **AC-25** IF the strategy places an order on the run's last bar, THEN the engine shall not fill it. (covers `ARCH-7.5`)
- **AC-26** WHEN the run's last bar is reached with a position open, the engine shall close it at that bar's close, a long at the bid and a short at the bid plus the spread, with exit reason `end_of_run`. (covers `BTS-1.8`)
- **AC-27** WHILE a position is open, the engine shall refuse an order that opens a second position, so at most one position of `volume` lots is open at a time. (covers `BTS-1.2`) *Changed after this spec was done, by B1-execution AC-18, AC-24 (D-3), 2026-12-09: an entry in the position's direction adds to it; one against it is recorded as rejected, not refused with an error.*
- **AC-28** WHEN the fast simple moving average of the close crosses above the slow one on a bar, `sample_ma_cross` shall close any short position and open a long one. When it crosses below, it shall close any long position and open a short one. (covers `BTS-1.6`) *Changed after this spec was done, by B1-independent-positions AC-47 (D-9), 2026-12-17: in `hedging` mode a cross opens its position and closes none.*
- **AC-29** The `sample_ma_cross` parameter schema shall accept `fast` from 2 to 200 (default 10) and `slow` from 3 to 500 (default 30) **[P]**, and reject a config whose `fast` is not below `slow`. (covers `BTS-1.7`)
- **AC-30** WHEN a trade closes, the engine shall compute its result as `(exit − entry) × direction / point` in points and `(exit − entry) × direction × contract size × volume` in USD, where direction is 1 for a long and −1 for a short (D-5). (covers `BTS-1.8`) *Changed after this spec was done, by B1-costs-margin AC-19 (D-8), 2026-12-09: the result in USD is net: this price result plus the trade's commission and swap; the result in points stays the price result.*

### Determinism

- **AC-31** WHEN the same config, period and seed run twice on the same cached bars, the two runs' `trades.parquet` and `metrics.json` shall be byte-identical. (covers `B1.25`, `BTS-1.10`)
- **AC-32** The strategy context shall offer a random number generator seeded only from the run's seed, which is `--seed` or 0 when it is not given, and the run record shall hold that seed (D-8). (covers `B1.25`)
- **AC-33** IF code in `domain` or `app` imports `time`, `random`, `secrets` or `uuid`, or calls `datetime.now`, `datetime.utcnow`, `datetime.today` or `date.today`, THEN `./check.sh` shall fail (D-8). (covers `B1.25`, `ARCH-7.4`)

### Run folder and output

- **AC-34** WHEN a run finishes, `bt run` shall write `runs/<run_id>/` with `record.json`, `metrics.json` and `trades.parquet`. The run ID is a new ULID (`backtester/main-spec` D-9). (covers `BTS-1.9`) *Changed after this spec was done, by B1-minimal-chart AC-1 and AC-4 (D-1, D-2), 2026-12-07: the run folder also holds `bars.parquet` and `elements.parquet`.* *Changed after this spec was done, by B1-execution AC-34, AC-38, 2026-12-09: the run folder also holds `orders.parquet` and `signals.parquet`.*
- **AC-35** The run's `record.json` shall hold the run ID, the creation time (UTC), the strategy type and its version, the engine version, the code commit (`APP_VERSION`), the account login and server, the broker profile id and the SHA-256 of its file, the symbol with its digits, contract size and profit currency, the timeframe, the period as given and in UTC, the config and its SHA-256, the seed, the bar count, the first and last bar's open time (UTC), and a SHA-256 of the bars. (covers `BTS-1.10`)
- **AC-36** The run's `trades.parquet` shall hold one row per trade with its direction, entry time (UTC), entry price, exit time (UTC), exit price, volume, result in points, result in USD and exit reason (`signal` or `end_of_run`). (covers `BTS-1.8`) *Changed after this spec was done, by B1-execution AC-39, AC-40 (D-4), 2026-12-09: trades also hold `initial_sl`, `initial_tp` and `ambiguous`; exit reasons add `stop_loss` and `take_profit`.* *Changed after this spec was done, by B1-costs-margin AC-19 (D-8), 2026-12-09: trades also hold `commission` and `swap`, and the result in USD is net of them.*
- **AC-37** The run's `metrics.json` shall hold the number of trades, wins, win rate (null with no trades), net result in points and in USD, starting balance (100,000 USD), final balance, and maximum drawdown of the closed-trade balance in points and in USD, each computed only from the run's trades (D-5). (covers `BTS-1.8`, `ARCH-7.3`) *Changed after this spec was done, by B1-costs-margin AC-20 (D-5), 2026-12-09: the starting balance is the config's `account.balance` (default 100,000), and metrics add `commission_usd` and `swap_usd`.*
- **AC-38** IF a run fails or is stopped before it finishes, THEN `bt run` shall leave no folder under `runs/` for it, and it shall never write into an existing run folder. (covers `BTS-1.10`)
- **AC-39** WHEN a run finishes, `bt run` shall print to stdout, in this order: the time zone its times are shown in, the run ID, the strategy type and version, the symbol and timeframe, the period in broker time and in local time (AC-42), the bar count with the first and last bar's time, the metrics of AC-37 in points and USD, and the run folder. (covers `BTS-1.8`, `ARCH-7.6`) *Changed after this spec was done, by B1-minimal-chart AC-7 (D-5), 2026-12-07: the run link follows the run folder as the last line.* *Changed after this spec was done, by B1-execution AC-57, 2026-12-09: an orders, signals and ambiguous-trades line follows the metrics.* *Changed after this spec was done, by B1-costs-margin AC-21, 2026-12-09: a `costs:` line follows the orders line.*

### Times for people

- **AC-40** WHERE `BT_TIMEZONE` names an IANA time zone, `bt run`, `bt mt5 smoke`, `bt mt5 info` and `bt mt5 depth` shall show every time in that zone as `YYYY-MM-DD HH:MM[:SS] ±HH:MM`, with the offset valid at that time (D-1). (covers `ARCH-7.6`)
- **AC-41** WHERE `BT_TIMEZONE` is not set, `bt` shall show times in UTC with the label `+00:00`; IF it names an unknown zone, THEN `bt` shall exit 1 with `unknown time zone in BT_TIMEZONE: <value>`. (covers `ARCH-7.6`)
- **AC-42** WHEN `bt run` gets `--from <d1> --to <d2>`, it shall use the bars whose open time falls from `<d1>` 00:00 to `<d2>`+1 day 00:00 in broker server time, and print both bounds in broker time (labelled `server`) and in the local zone of AC-40 (D-2). (covers `ARCH-7.6`, `BTS-1.2`)
- **AC-43** WHEN `./bt.sh <target> <bt arguments>` runs, it shall run `bt <bt arguments>` in the `app` service of that target, with `BT_TIMEZONE` set to the time zone of the machine it runs on, print the `docker` command to stderr first, and exit with `bt`'s exit code. (covers `ARCH-6.9`)
- **AC-44** IF `./bt.sh` cannot find the machine's time zone, THEN it shall print `local time zone unknown, showing UTC` to stderr and run `bt` without `BT_TIMEZONE`. (covers `ARCH-6.9`)
- **AC-45** WHEN `./status.sh <target>` prints the containers' last start times, it shall show them in the time zone of the machine it runs on, in the format of AC-40 (D-1). (covers `ARCH-6.7`)

### Deploy

- **AC-46** WHEN `./deploy.sh server` has exited 0, `./bt.sh server run strategies/sample_ma_cross/eurusd_h1.json --from 2025-01-01 --to 2025-12-31` shall exit 0 and write a run on the server. (covers `B1.25`, `ARCH-2.5`)
- **AC-47** WHEN the AC-46 command runs a second time on the server, `bt run` shall make no bridge request, and the second run's `trades.parquet` and `metrics.json` shall be byte-identical to the first run's. (covers `B1.25`, `BTS-1.10`)
- **AC-48** The `app` service shall mount the named volumes `price-cache`, `runs` and `db` and get `MT5_LOGIN` and `MT5_SERVER`, but not `MT5_PASSWORD`, from the target file. `./deploy.sh` and `./stop.sh` shall keep those volumes. (covers `ARCH-6.6`)

## 6. Edge cases

- 6.1 `--to` after the newest bar or in the future → cache periods that have not started are not requested; the run ends at the newest bar.
- 6.2 History starts after `--from` → the run uses the bars that exist; the summary's first bar shows where it starts (AC-39). The stop comes with `B1-market-data` (3.1).
- 6.3 Weekends, holidays and other holes in the bars → no bars there; the strategy sees the next bar when it comes. Gaps are reported by `B1-market-data`.
- 6.4 Fewer bars than `slow` → no trades; the run is stored with 0 trades and a null win rate (AC-37).
- 6.5 A period bound falls on a DST change of the broker's server time → converted by the profile's rule (`B0-mt5-bridge` 6.3).
- 6.6 Two `bt run` at the same time → cache files are written whole or not at all (AC-21), so both read the same bars. The second insert of the same account or instrument row keeps the first one.
- 6.7 The bridge is down and the run needs nothing from it → the run works (AC-20). The bridge is down and the run needs a period → the texts of `B0-mt5-bridge` AC-18 and AC-19, exit 1, no run folder.
- 6.8 A new demo account on the same broker, after the old one expired → a new account row with the same profile; the cache is kept per profile, so the new account reuses it.
- 6.9 A broker profile file is edited (a symbol added) → the account row keeps its profile id; each run records the file's SHA-256 (AC-35).
- 6.10 The broker changes a symbol's digits or contract size → the stored instrument data is kept until `B1-reference-data` replaces it (3.6). Each run records the values it used (AC-35).
- 6.11 A bar from the bridge with a non-finite price → `bt run` exits 1 with `bad bar from MT5: <symbol> <timeframe> <time>` and stores nothing for that period **[P]**.
- 6.12 A run with `BT_TIMEZONE` in a zone with DST → each time shows the offset valid at that time (AC-40), so one summary can show two offsets.
- 6.13 Times in done specs, `docs/guides/data-sources.md` and `INSIGHTS.md` labelled Kyiv → left as they are. They record measured facts, and their label says which zone.

## 7. Non-functional requirements

- 7.1 Security: `app` gets the MT5 login and server but not the password (AC-48). `bt run` only reads from MT5 and places no order.
- 7.2 Reliability: cache files and run folders appear whole or not at all (AC-21, AC-38). SQLite runs in WAL mode (`backtester/main-spec` 4.2.3).
- 7.3 Observability: fetch progress and errors go to stderr, results to stdout (AC-22, AC-39).
- 7.4 Load on the terminal: at most one `account`, one `symbols` per new symbol and one `bars` per missing or unfinished cache period per run. A cache period stays under the bridge's 100,000-bar limit (`B0-mt5-bridge` AC-7): an M1 month has at most about 45,000 bars.

## 8. Inputs (provenance)

- 8.1 Strategy config, written by the admin — [deterministic: `strategies/<type>/<name>.json` in the image]
- 8.2 Broker profiles — [reused: `B0-mt5-bridge` D-3, `brokers/*.json`]
- 8.3 `MT5_LOGIN` and `MT5_SERVER` — [deterministic: `deploy/targets/<target>.env`]
- 8.4 MT5 accounts and instrument data — [deterministic: SQLite in the `db` volume]
- 8.5 Cached bars — [deterministic: Parquet in the `price-cache` volume]
- 8.6 Bars, the account check and symbol data — [external: the MT5 terminal through the bridge; per run 0 calls when everything is stored (AC-20), otherwise 1 `account`, 1 `symbols` per new symbol and 1 `bars` per missing or unfinished cache period]
- 8.7 The bridge client and the server time rule — [reused: `B0-mt5-bridge` AC-12, AC-14]
- 8.8 The caller's time zone — [deterministic: the machine running `./bt.sh` or `./status.sh`]
- 8.9 The container clock, for the run ID, the creation time and which cache periods have ended; read only in `entrypoints` and `adapters` — [deterministic: the host clock, synced (`deploy-ops` 2.7)]

## 9. Untrusted inputs

- 9.1 Strategy configs and `bt run` arguments → validated against the strict config schema, the type's parameter schema and the date format before any bridge request (AC-3, AC-6); data, never instructions: never run, followed or shown unescaped.
- 9.2 `BT_TIMEZONE` → checked against the IANA database (AC-41); never run.
- 9.3 Broker strings from the bridge: account server, profit currency, error texts → compared or printed as one line with control characters removed (`B0-mt5-bridge` 9.1); data, never instructions: never run, followed or shown unescaped.
- 9.4 Bars from the bridge → typed numbers checked to be finite before they are stored (6.11).

## 10. Decisions

- **D-1** Times for people are shown in the person's local time zone, each with its UTC offset (`2026-12-07 14:00 +02:00`); machines store and exchange UTC (founder, 2026-12-07). The web UI takes the zone from the browser and shows which zone it uses. `bt` takes it from `BT_TIMEZONE` and shows UTC without it. `./bt.sh` and `./status.sh` read the zone of the machine they run on **[P]**. This replaces `backtester/main-spec` D-12. It changes the output of `bt mt5 smoke`, `info` and `depth` (`B0-mt5-bridge` AC-26, `B0-data-sources` AC-6) and of `status.sh` (`B0-deploy-skeleton` AC-13) to AC-40 and AC-45; each of those items carries a note naming this spec. Why: traders and the founder are not always in Kyiv (BIZ-2.2.5), and an offset says exactly which zone a time is in. Rejected: Kyiv everywhere — wrong for anyone elsewhere; zone abbreviations (`EET`, `CST`) — ambiguous; the server's zone — the containers run on UTC.
- **D-2** A run period is a range of broker trading days: `--from` and `--to` are days in broker server time, and whenever a person sets or reads a period it is shown in broker time and in local time together (founder, 2026-12-07; the broker-day reading is **[P]**). Why: bars and the daily break belong to broker days, and the same request gives the same bars whoever sends it, so run reuse (B4.8) sees one request. Rejected: days in the user's local zone — the same command picks different bars for traders in different zones.
- **D-3** SQLite holds the MT5 accounts: login, server and broker profile id. `bt run` finds the account by `MT5_LOGIN` and `MT5_SERVER` and uses its profile with no terminal call. A new account gets the profile whose `mt5_server` matches and is stored. Before `bt run` requests anything from the bridge, it checks that the terminal is logged in to that account (founder, 2026-12-07). This replaces, for `bt run`, how `B0-mt5-bridge` D-3 picks the profile; `bt mt5` commands keep that rule. Why: one account per target (ARCH-3.2) is known from the target file, a fully cached run then needs no terminal (ARCH-3.6), and the check keeps D-3's guard against a profile that disagrees with the real account. Rejected: an `account` call on every run — needs the terminal for cached runs; `MT5_SERVER` alone with no table — no record of which accounts used which profile.
- **D-4** **[P]** Instrument data (digits, contract size, profit currency) is read from MT5 once per broker profile and symbol and kept in SQLite; the bridge's `symbols` operation returns the two new fields (AC-16). `B1-reference-data` replaces this table with the instrument specs dataset (B1.8). Why: the run needs them for points and USD, and reading them on every run loads the terminal for values that rarely change. Rejected: constants in code — wrong after a broker change; reading on every run — needs the terminal for cached runs. *Replaced by B1-reference-data D-9, 2026-12-08.*
- **D-5** Results are given in points and in USD, from a USD account with a starting balance of 100,000 (founder, 2026-12-07; `backtester/main-spec` 3.4.2). Only symbols that pay profit in USD can run until `B1-costs-margin` converts currencies (B1.23). Why: points compare runs across sizes, and USD is what a prop trader judges. Rejected: points only — no money view until B1-costs-margin. *Changed after this spec was done, by B1-costs-margin D-5, D-7, 2026-12-09: the starting balance comes from the config; conversion (B1.23) moved to `B5.9`, so the USD-only rule stays until then.*
- **D-6** `sample_ma_cross` is a real strategy type, shown in the UI like any other, with its config `strategies/sample_ma_cross/eurusd_h1.json` committed and copied into the image (founder, 2026-12-07). This replaces the "never shown in the UI" part of `backtester/main-spec` D-10. Why: the admin can open a simple, known strategy as an example. Rejected: hiding it — the founder wants it as an example.
- **D-7** **[P]** The skeleton's price cache keeps one Parquet file per broker profile, symbol, timeframe and ended cache period, written whole or not at all. A period that has not ended, and an empty answer, are never stored. `B1-market-data` adds snapshots (B1.6) on top. Why: an ended period never changes, so it is fetched once. The current one still grows, and storing it would need the versioning B1.6 brings. Rejected: storing the current period and topping it up — a changing file with no snapshot to name it. *Replaced in part by B1-market-data D-3, 2026-12-08: no yearly files for timeframes above M1; M1 months get versions (D-4).*
- **D-8** **[P]** Determinism is checked by lint: `domain` and `app` may not import `time`, `random`, `secrets` or `uuid` or call the clock (AC-33). Randomness comes from a generator the context seeds from the run's seed. Why: B1.25 becomes a property of the code, not of each author's care (`backtester/main-spec` 2.3). Rejected: relying on tests only — a hidden clock read shows only when a run happens to differ.

## 11. Open questions

_None._
