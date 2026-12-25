# B1: Run store: full metrics, complete run record and rerun, run index, tiers, backups

- Status: done
- Stage: `B1.26`, `B1.27`, `B1.29`, `B1.30` — Done when: "the founder's first strategy runs from a JSON config on the server and gives reproducible metrics, and the run records every version it ran on."
- Supersedes: — (settles `backtester/main-spec` D-6 and 4.3, and `B1-minimal-chart` D-1; see D-1, D-2)
- Changed later: B2-run-viewer (2026-12-11, after this spec was done): AC-40
- Changed later: run-origin-2026-12-13 (2026-12-13, after this spec was done): AC-12, AC-13, AC-16, D-1
- Changed later: B3-live-runner (2026-12-14, after this spec was done): D-1
- Changed later: B3-live-launcher (2026-12-15, after this spec was done): AC-16, AC-25
- Changed later: B3-drift-check (2026-12-15, after this spec was done): AC-37
- Changed later: B1-independent-positions (2026-12-17, after this spec was done): AC-1
- Changed later: A0-skeleton (2026-12-25, after this spec was done): AC-43

## 1. Problem and motivation

- 1.1 A run stores the skeleton's metrics only (`B1-walking-skeleton` AC-37 plus the cost totals of `B1-costs-margin` AC-20): no average R, profit factor, expectancy, consecutive losses, worst day or equity curve, and a win counts by points, not by money (`B1-costs-margin` 3.7).
- 1.2 `record.json` already names the engine, strategy type version, code commit (`app_version`), broker profile and its hash, config and its hash, seed, fill model, pinned M1 month versions and dataset versions. It lacks the strategy's name and the requester, and nothing shows that the record really reproduces the run (`B1-market-data` 3.4, `B1-strategy-sdk` 3.6).
- 1.6 To see how one change affects a strategy, the admin must today copy a run's parameters into a config by hand and may change something else by mistake. A rerun takes everything from the stored run and changes only what is named (BTS-1.40; founder, 2026-12-10).
- 1.3 Runs are found only by their ID: there is no index, so no run can be found by strategy, instrument, period or requester (BTS-1.9), and no tier can be counted (B1.29).
- 1.4 Run folders, SQLite, datasets and the price cache live in Docker volumes with no backup. The cache can't always be fetched again: the broker may stop serving old history (skill `deploy-ops` 5.3).
- 1.5 The user is the admin (the founder), who judges the first strategy by its stored results and must trust that a run can be reproduced (B1's "Done when").

## 2. Goals

- 2.1 The full metric set of B1.26 in `metrics.json`, an equity curve in `equity.parquet`, and the metrics in the `bt run` summary.
- 2.2 A complete run record with the strategy name, the requester and a record hash, and `bt rerun <run_id>`, which makes a new run from a stored run's config, period, seed and data versions, with only the changes given (B1.27, BTS-1.40, D-3).
- 2.3 The final storage layout: run folders as the source of truth plus a SQLite run index; `bt runs` finds runs by strategy, instrument, period and requester (D-1, BTS-1.9).
- 2.4 Tiers per strategy from the index, shown by `bt tiers` (B1.29).
- 2.5 A daily backup on the server's own disk, a tried restore, and disk and backup warnings in `status.sh` (B1.30, D-7, D-10).

## 3. Non-goals

- 3.1 `BTS-1.21` — showing the tier in the web UI, in API strategy lists and to the assistant belongs to `B2.5` and `B4.1`; this spec shows it only in `bt tiers`.
- 3.2 Run search, metrics and the equity curve in the REST API, MCP and web UI — `B4.1`, `B4.13`, `B2.2`, `B2.5`. The API keeps its shape (AC-40). This also leaves the equity-curve view of `BTS-1.8` to `B2.2`.
- 3.3 The prop-challenge check of `BTS-1.17` (daily loss limits, intrabar equity drawdown) — `B5.6`; it is skipped for now by `BTS-1.17` itself.
- 3.4 Run reuse (`B4.8`): the record hash is the key it will use (D-4), but `bt run` and `bt rerun` always compute.
- 3.5 Failed, queued, running and cancelled runs in the index — they come with jobs (`B4.6`); only completed historical runs are stored and indexed.
- 3.6 Off-server backups — later (founder, 2026-12-09, D-7). Alerting on disk or backup warnings — `B5.4`.
- 3.7 Backing up the `mt5-terminal` volume — the terminal is reinstalled and logs in from the target file (`B0-mt5-terminal`).
- 3.8 Deleting runs — all runs are kept (B1.30).
- 3.9 Rerunning on the original run's code — old code is not kept: a rerun runs on the current code and warns when a version differs (AC-22, D-3).
- 3.10 `B4.17` — saving a run's parameters as a named config, and rerun from the UI and the API, stay in B4; this spec gives rerun on the `bt` CLI only (D-3).
- 3.11 A command that repeats a run only to compare it and stores nothing — no use to the founder (founder, 2026-12-10); reproducibility is shown by AC-23 in tests.

## 4. User stories

- 4.1 As the admin, I run `./bt.sh server rerun 01JF… --set params.fast=12` on a run from last week and compare the new run's metrics with the old one's, knowing that only `fast` changed, unless a warning says the code or data changed too.
- 4.2 As the admin, I run `./bt.sh server runs --strategy margin_zone_e50/xauusd_h1 --from 2024-01-01` and open the newest run from the link at the end of its line.
- 4.3 As the admin, I run `./status.sh server` and see when the last backup ran and whether the disk is filling up.

## 5. Acceptance criteria

### Metrics (B1.26)

- **AC-1** WHEN `bt run` stores a run, `metrics.json` shall hold the keys of `B1-walking-skeleton` AC-37 and `B1-costs-margin` AC-20 plus `losses`, `gross_profit_usd`, `gross_loss_usd`, `profit_factor`, `expectancy_usd`, `expectancy_points`, `avg_r`, `r_trades`, `max_drawdown_pct`, `max_consecutive_losses` and `worst_day`. (covers `B1.26`, `BTS-1.8`) *Changed after this spec was done, by B1-independent-positions AC-26, AC-27 (D-6, D-7), 2026-12-17: hedging runs also hold `max_open_positions` and `peak_open_risk_usd`.*
- **AC-2** The metrics shall count a trade as a win when its `usd` (net of commission and swap) is above 0 and as a loss when it is below 0 **[P]**. (covers `B1.26`, `BTS-1.17`)
- **AC-3** The metrics shall give `profit_factor` as `gross_profit_usd` divided by `gross_loss_usd` (the sum of the wins' `usd`, and the absolute sum of the losses' `usd`), rounded to 2 decimals, and `null` when there is no loss. (covers `B1.26`)
- **AC-4** The metrics shall give `expectancy_usd` as `net_usd` divided by `trades`, rounded to 2 decimals, and `expectancy_points` as `net_points` divided by `trades`, rounded to 1 decimal, both `null` when there are no trades. (covers `B1.26`)
- **AC-5** The metrics shall give a trade's R as its `points` divided by the distance from its entry price to its initial stop loss in points, `avg_r` as the mean R of the trades with an initial stop loss at a distance above 0 from the entry price, rounded to 2 decimals (`null` when there is no such trade), and `r_trades` as the number of those trades **[P]**. (covers `B1.26`)
- **AC-6** The metrics shall give `max_drawdown_pct` as the largest `(peak − balance) / peak × 100` over the equity curve of AC-9, rounded to 2 decimals. (covers `B1.26`)
- **AC-7** The metrics shall give `max_consecutive_losses` as the longest run of consecutive losses in the order of `trades.parquet`, 0 when there is none. (covers `B1.26`)
- **AC-8** The metrics shall give `worst_day` as `{"day": "YYYY-MM-DD", "usd": <sum>}` for the broker server-time date of exit with the lowest sum of trade `usd`, the earliest such date on a tie, and `null` when there are no trades **[P]**. (covers `B1.26`)
- **AC-9** WHEN `bt run` stores a run, the run folder shall hold `equity.parquet` with columns `time` (UTC), `balance` and `drawdown_usd`: a first row at the period start with the starting balance, then one row per trade at its exit time with the balance after it, in the order of `trades.parquet` **[P]**. (covers `B1.26`, `BTS-1.8`)
- **AC-10** WHEN a run has no trades, `metrics.json` shall hold `null` for `win_rate`, `profit_factor`, `expectancy_usd`, `expectancy_points`, `avg_r` and `worst_day`, and 0 for the counts and drawdowns. (covers `B1.26`)
- **AC-11** WHEN `bt run` finishes, its summary shall print every metric of AC-1, USD with 2 decimals, points with 1, ratios with 2 and the win rate as a percentage with 2 **[P]**. (covers `B1.26`, `BTS-1.8`)

### Run record and rerun (B1.27)

- **AC-12** WHEN `bt run` stores a run, `record.json` shall hold `strategy.name` (the config file's name without `.json`), `requester` and `record_sha256`, beside the keys it already holds. (covers `B1.27`, `BTS-1.10`) *Changed after this spec was done, by run-origin-2026-12-13 AC-1, 2026-12-13: the record also holds `origin`, what the run was edited from.*
- **AC-13** The run record shall give `record_sha256` as the SHA-256 of the record's canonical JSON without `run_id`, `created_utc`, `requester`, `app_version`, `rerun_of` and `record_sha256` itself (D-4). (covers `B1.27`) *Changed after this spec was done, by run-origin-2026-12-13 AC-4 (D-1), 2026-12-13: the hash also leaves out `origin`.*
- **AC-14** WHERE `bt run` is given `--requester <id>`, the run record shall hold that ID; without it, `admin` **[P]**. (covers `B1.27`, `BTS-1.9`)
- **AC-15** IF `--requester` does not match `^[a-z0-9_-]{1,64}$`, THEN `bt run` shall exit 2 with `--requester must match [a-z0-9_-]{1,64}` and store nothing. (covers `B1.27`)
- **AC-16** WHEN `bt rerun <run_id>` names a stored run, it shall make and store a new run, as `bt run` does (run folder, index row, summary, link), from the record's `config`, `period.from`, `period.to`, `seed` and `strategy.name`, without reading any strategy config file (D-3). (covers `B1.27`, `BTS-1.10`, `BTS-1.40`) *Changed after this spec was done, by run-origin-2026-12-13 AC-2, 2026-12-13: `bt rerun` also reads the base config for the new run's origin; the run is still made from the record.* *Changed after this spec was done, by B3-live-launcher AC-52 (D-9), 2026-12-15: for a run of mode `live` whose record's config holds no `costs`, the new run is made from that config with `costs` set to the bar Costs (`spread_points` `"bar"`, every other Costs field at its default).*
- **AC-17** WHERE `bt rerun` is given `--set <field>=<value>`, once or more, it shall replace the value at that dot-separated path of the config, reading `<value>` as JSON, or as a JSON string when it is not valid JSON **[P]**. (covers `BTS-1.40`)
- **AC-18** WHERE `bt rerun` is given `--from`, `--to`, `--seed`, `--requester` or `--accept-short-history`, it shall use them as `bt run` does, in place of the record's period and seed. (covers `BTS-1.40`)
- **AC-19** WHEN a rerun needs an M1 month for which the original run read a stored version, and that version is still in the cache with the hash the record gives, the rerun shall read that version; any other month it shall read as `bt run` does. (covers `B1.27`, `BTS-1.40`)
- **AC-20** WHEN a rerun resolves a dataset the original run's record lists, it shall read the version the record gives. (covers `B1.27`, `BTS-1.40`)
- **AC-21** WHEN `bt rerun` stores the new run, its `record.json` shall hold `rerun_of` with the original run's ID, and its summary shall print `rerun of: <run_id>`. (covers `BTS-1.40`)
- **AC-22** IF the record's engine version, strategy type version, fill model version or `app_version` differs from the running code's, THEN `bt rerun` shall print `warning: <what> <stored>, now <current>` to stderr for each and go on. (covers `B1.27`, `BTS-1.40`)
- **AC-23** WHEN `bt rerun` is given no `--set`, `--from`, `--to` or `--seed`, the code versions of AC-22 but `app_version` are unchanged, the MT5 account (`MT5_LOGIN`, `MT5_SERVER`) is the one in the original's record, and every month and dataset version the original run read is read again per AC-19 and AC-20, the new run's trades, orders, signals, chart elements, equity curve, metrics, quality summary and `record_sha256` shall equal the original run's. (covers `B1.27`, `BTS-1.10`)
- **AC-24** IF a stored month version or dataset version the record gives is missing or its hash differs, THEN `bt rerun` shall print `warning: <symbol> <month> v<n> missing` (or `dataset <name> v<n> missing`, or `… changed`) to stderr and read it as `bt run` does. (covers `B1.27`)
- **AC-25** IF a `--set` argument is not `<field>=<value>` with `<field>` matching `^[a-z0-9_]+(\.[a-z0-9_]+)*$`, or names no field of the stored config, THEN `bt rerun` shall exit 2 with `--set must be <field>=<value>` or `--set <field>: no such field in the config of <run_id>`, and store nothing. (covers `BTS-1.40`) *Changed after this spec was done, by B3-live-launcher AC-53 (D-9), 2026-12-15: for such a live run, the fields of the bar Costs count as fields of the stored config.*
- **AC-26** IF the run ID is not a valid run ID or no such run folder exists, THEN `bt rerun` shall exit 2 with `no run <run_id>`. (covers `B1.27`)
- **AC-27** IF the config after the changes does not pass its strategy type's schema, or names a type that no longer exists, THEN `bt rerun` shall exit 1 with `run <run_id> config: ` and the error `bt run` gives for that config, and store nothing. (covers `B1.27`, `BTS-1.40`)
- **AC-56** WHEN `bt run` stores a run, the run record's `config` shall pass the validation `bt run` applies to a config file, and the config that validation gives shall be stored as the same `config` (D-11). (covers `B1.27`, `BTS-1.10`)
- **AC-57** WHEN a config sets `costs.min_spread_points` to 0 while `costs.spread_points` is an integer, `bt run` and `bt rerun` shall accept it and run as they do with no floor given (D-11). (covers `B1.27`)

### Run index and finding runs (BTS-1.9)

- **AC-28** WHEN `bt run` has renamed a run folder into place, it shall add one row to the SQLite `runs` table with the run ID, created time, strategy type, strategy name, symbol, lowest timeframe, period first and last broker day, requester, `record_sha256`, trades and net USD. (covers `B1.27`, `BTS-1.9`)
- **AC-29** IF writing the index row fails after the folder is in place, THEN `bt run` shall keep the folder, print `run stored but not indexed; run bt runs reindex` to stderr and exit 0. (covers `BTS-1.9`)
- **AC-30** WHEN `bt runs` is given any of `--type`, `--strategy <type>/<name>`, `--symbol`, `--requester`, `--from`, `--to`, it shall list only the indexed runs that match every filter given, where `--from`/`--to` match runs whose period overlaps that range of broker days. (covers `BTS-1.9`)
- **AC-31** The `bt runs` list shall show one line per run, newest first, at most `--limit` lines (default 50, at most 500), each with the run ID, created time in `BT_TIMEZONE` with its UTC offset, `<type>/<name>`, symbol, timeframe, period, requester, trades, net USD and the run link. (covers `BTS-1.9`, `BTS-1.11`)
- **AC-32** WHEN no indexed run matches, `bt runs` shall print `no runs` and exit 0. (covers `BTS-1.9`)
- **AC-33** IF a filter value is malformed (a date not `YYYY-MM-DD`, `--strategy` not `<type>/<name>`, a limit outside 1–500), THEN `bt runs` shall exit 2 naming the option. (covers `BTS-1.9`)
- **AC-34** WHEN `bt runs reindex` runs, it shall add a row for every run folder without one, drop every row without a folder, leave the folders unchanged, and print `indexed <n>, added <a>, dropped <d>, skipped <s>`. (covers `BTS-1.9`, `B1.30`)
- **AC-35** WHEN `bt runs reindex` indexes a run stored before this spec, the row shall have an empty strategy name, requester `admin`, and the `record_sha256` that AC-13 gives for its record. (covers `BTS-1.9`)

### Tiers (B1.29)

- **AC-36** WHEN `bt tiers` runs, it shall list each strategy, every config under `strategies/<type>/<name>.json` and every type and name in the index, sorted by type and name, with its run count, tier and whether it is validated. (covers `B1.29`, `BTS-1.18`, `BTS-1.19`)
- **AC-37** The `bt tiers` run count shall be the number of distinct `record_sha256` values among the strategy's indexed runs, and the tier `untested` at 0, `rare` from 1 to N, `popular` above N; a strategy is validated when its count is at least 1. (covers `B1.29`, `BTS-1.18`, `BTS-1.19`, `BTS-1.20`) *Changed after this spec was done, by B3-drift-check AC-19 (D-2), 2026-12-15: a replay of a live or signal run is not counted.*
- **AC-38** WHERE `BT_TIER_N` is set, `bt tiers` shall use it as N; without it, 10. (covers `BTS-1.20`)
- **AC-39** IF `BT_TIER_N` is not a positive integer, THEN `bt tiers` shall exit 2 with `BT_TIER_N must be a positive integer`. (covers `BTS-1.20`)

### API

- **AC-40** WHEN an API endpoint names a run stored before or after this spec, the API shall answer with the fields it answered with before this spec. (covers `ARCH-5.4`) *Changed after this spec was done, by B2-run-viewer AC-5, AC-6, 2026-12-11: the trades answer adds `initial_sl` and `initial_tp`, and the run answer's record adds `strategy.name` and `requester`; no field is removed.*

### Backups and disk (B1.30)

- **AC-41** WHERE a target file sets `BACKUP_DIR`, the deployed stack shall take a backup once a day at 03:00 Kyiv time (`Europe/Kyiv`) into a `restic` repository at `BACKUP_DIR` on the host, outside every Docker volume, also after a reboot or a redeploy **[P]**. (covers `B1.30`)
- **AC-42** WHEN a backup runs, it shall store one snapshot holding the run folders, a consistent copy of the SQLite database made with SQLite's backup API, the dataset versions and the price cache, and no `.partial/` folder or temporary file. (covers `B1.30`)
- **AC-43** WHEN a backup succeeds, it shall keep 7 daily, 4 weekly and 6 monthly snapshots and remove older ones **[P]**. (covers `B1.30`) *Changed after this spec was done, by `A0-skeleton` AC-60 (D-6), 2026-12-25: the retention applies to all of the repository's snapshots, whichever container took them; snapshots carry the fixed host `backtester`, and `forget` no longer groups them by host.*
- **AC-44** WHEN `./backup.sh <target>` runs, it shall take one backup now, print the snapshot ID and the repository size, and exit 0. (covers `B1.30`)
- **AC-45** WHEN `./restore.sh <target> <snapshot|latest> <dir>` runs, it shall restore that snapshot into `<dir>` on the target's host, and the restored database shall pass `PRAGMA integrity_check` and the restored run folders shall equal the snapshot's; B1.30 counts as met only after this has worked once on `server` (skill `deploy-ops` 5.4). (covers `B1.30`)
- **AC-46** IF `<dir>` is not empty or lies inside a Docker volume, THEN `./restore.sh` shall exit 2 with `restore needs an empty folder outside the volumes` and change nothing. (covers `B1.30`)
- **AC-47** IF a scheduled backup fails, THEN it shall log one JSON line with the error, and the next day's backup shall still run. (covers `B1.30`)
- **AC-48** WHEN `./status.sh <target>` runs on a target with `BACKUP_DIR`, it shall print `backup: last <time in the caller's zone with UTC offset>, snapshot <id>, repository <size>`, or `backup: none`. (covers `B1.30`)
- **AC-49** IF the last successful backup is older than 26 h, or there is none on a target with `BACKUP_DIR`, THEN `./status.sh` shall print a line starting `WARNING backup`. (covers `B1.30`)
- **AC-50** IF `/` on the target's host is more than 85 % used, THEN `./status.sh` shall print a line starting `WARNING disk` with the used percentage **[P]**. (covers `B1.30`)
- **AC-51** The backtester shall offer no command or endpoint that deletes a run folder. (covers `B1.30`)
- **AC-52** IF `./backup.sh` fails to take the backup, THEN it shall print the error and exit 1. (covers `B1.30`)

### Run index and tiers: more cases

- **AC-53** IF `WEB_BASE_URL` is not set, THEN `bt runs` shall leave the link out of every line and print `WEB_BASE_URL not set; no run links` to stderr once. (covers `BTS-1.9`, `BTS-1.11`)
- **AC-54** IF a run folder's `record.json` cannot be read or lacks a key the index row needs, THEN `bt runs reindex` shall leave it unindexed, print `skipped <run_id>: <reason>` to stderr, count it in `skipped`, and exit 0. (covers `BTS-1.9`)
- **AC-55** WHERE an indexed run has an empty strategy name, `bt runs` and `bt tiers` shall show it as `<type>/-`. (covers `BTS-1.9`, `B1.29`)

## 6. Edge cases

- 6.1 Two `bt run`s finish at the same time → two ULIDs, two folders, two index rows (SQLite WAL, `backtester/main-spec` 4.2.3).
- 6.2 A backup runs while `bt run` writes → the run is in `.partial/` (excluded) or already renamed whole; SQLite is copied through its backup API (AC-42).
- 6.3 A backup runs while `bt data refetch` writes a month → the new version appears whole or not at all (`B1-market-data` D-4); a half-written temp file is excluded (AC-42).
- 6.4 The disk fills up during a backup → the backup fails (AC-47); `status.sh` shows both warnings (AC-49, AC-50).
- 6.5 Rerun on `local` of a run made on `server` → months and dataset versions that `local` lacks or holds with another hash warn (AC-24) and are read as `bt run` reads them, fetching from MT5 what the cache lacks.
- 6.6 Two runs differ only in requester → one `record_sha256`, counted once in the tier (AC-37).
- 6.7 A config file renamed after its runs → the old name stays in the index and in `bt tiers` with its runs; the new name starts at `untested`.
- 6.8 A trade with no initial stop loss, or with its initial stop loss at its entry price → no R; counted outside `r_trades` (AC-5).
- 6.9 A run with `app_version` `dev` (not deployed) → a rerun warns per AC-22, like any other code change.
- 6.10 A loss streak that crosses a breakeven trade (`usd` exactly 0) → the breakeven trade ends the streak (AC-7: not a loss).
- 6.11 `record.json` edited by hand → `bt rerun` runs what it says: the config is validated (AC-27), a changed version warns (AC-22).
- 6.12 The original run reached a month that had not ended, so it was fetched and never stored → the rerun reads that month as `bt run` does: from MT5 while it has not ended, from the cache once it has, so the result may differ from the original's (AC-19).
- 6.13 A rerun of a rerun → `rerun_of` names the run it was made from, not the first one.
- 6.14 `--set symbol=…` → the original's months are of another symbol, so every month is read as `bt run` does (AC-19); the dataset versions stay pinned (AC-20).
- 6.15 `--from` or `--to` widens the period → months outside the original's are read as `bt run` does; a pinned dataset that does not cover the new period gives the coverage warning of `B1-reference-data` AC-31.
- 6.16 A rerun of a run stored before this spec → its record has no strategy name, and runs before `B1-market-data` or `B1-reference-data` have no month or dataset versions: the rerun stores an empty name and reads what is not pinned as `bt run` does.
- 6.17 `--set params.x=12` where the stored config has no `x` → refused (AC-25); a parameter left at its default is in the stored config, since the record holds the config with defaults filled in (`B1-strategy-sdk`).
- 6.18 The demo account changed since the original run (a demo account expires, `MT5_LOGIN` replaced) → the rerun runs on the new account like any other change: its record holds the new account, so its `record_sha256` differs and the tier counts it as another run (AC-13, AC-37); no warning, not an error (founder, 2026-12-10).
- 6.19 A rerun of a fixed-spread run stored before D-11 → its record holds `min_spread_points: 0`, which is accepted (AC-57); the rerun runs and its config hash equals the original's.
- 6.20 `--set costs.min_spread_points=2` on a fixed-spread run → refused per `B1-costs-margin` AC-3 through AC-27; `--set costs.spread_points="bar"` with it in the same rerun → accepted.

## 7. Non-functional requirements

- 7.1 Performance: `bt runs` and `bt tiers` answer within 1 s with 10,000 indexed runs **[P]**. `bt rerun` takes the time and memory of a `bt run` over the same period (2.6 GiB for 5 years of M1 on `server`, `backtester/INSIGHTS.md` 2026-12-09), so it shares the rule of one big run at a time.
- 7.2 Disk: a backup adds only changed files (restic deduplication); `BACKUP_DIR` is on the same disk as the volumes until D-7 changes.
- 7.3 Observability: the scheduled backup logs one JSON line per run with its result, snapshot ID and duration (`backtester/main-spec` 4.8.1).
- 7.4 Security: `restic`'s repository password lives only in `deploy/targets/*.env`; `*.env.example` gets a placeholder.

## 8. Inputs (provenance)

- 8.1 Run folders: trades, orders, signals, elements, quality, record — [reused: `B1-walking-skeleton`, `B1-execution`, `B1-costs-margin`, `adapters/storage/run_files`]
- 8.2 Metrics and equity curve — [deterministic: the run's trades and starting balance]
- 8.3 A rerun's config, period, seed, and the M1 month and dataset versions its original read — [deterministic: the original's `record.json`, the Parquet price cache and the dataset store]
- 8.6 Months a rerun cannot read from a pinned version — [external: MT5 bridge, as `bt run`: only months the cache lacks, plus the month that has not ended]
- 8.4 Run index and tiers — [deterministic: SQLite, rebuilt from run folders]
- 8.5 Backups — [deterministic: Docker volumes copied to a `restic` repository on the host disk]

## 9. Untrusted inputs

- 9.1 `bt rerun`, `bt runs` and `bt tiers` arguments (run ID, `--set` fields and values, filters, requester) — the run ID must pass `is_run_id` before any path is built; other values must match their pattern (AC-15, AC-33); data, never instructions, and never part of an SQL string (bound parameters).
- 9.2 `record.json` and Parquet files read back from run folders — written by `bt run` but editable on disk: the config, after `--set`, is validated against the type's schema (AC-27), versions are compared, and text from them is printed escaped (`clean`); never run.
- 9.3 `BT_TIER_N` and `BACKUP_DIR` from the environment — validated (AC-39) and used as a number and a path only.

## 10. Decisions

- **D-1** Final run storage: `runs/<run_id>/` folders, written once, are the source of truth; the SQLite `runs` table is an index derived from them and rebuilt by `bt runs reindex`. Settles `backtester/main-spec` D-6 and 4.3.3–4.3.4 for historical runs. Why: a lost or broken index never loses a run, and backups need the folders only to restore runs. Rejected: SQLite as the source of truth — a failed write after the folder exists would lose the run; folders only — no query by strategy, period or requester (BTS-1.9). *Replaced in part by run-origin-2026-12-13 D-3, 2026-12-13: `record.json` may change, only through a rename by Save as config… (AC-14), which sets `strategy.name`, the `period` inside `config`, `config_sha256` and `record_sha256` and changes the run's index row in the same transaction.* *Replaced in part by B3-live-runner D-1, 2026-12-14: a live or signal run's folder is written from its start and grows while it runs; nothing in it changes after the run ends.*
- **D-2** **[P]** Each run keeps its own `bars.parquet`; runs don't point to the cache snapshot instead. Settles `B1-minimal-chart` D-1. Why: the cache never keeps an unfinished period (`B1-walking-skeleton` D-7), so a run reaching the current month could not be charted from it, and a self-contained folder is what a backup restores. Rejected: a pointer to the snapshot — smaller, but unfinished months and a lost cache break the chart.
- **D-3** `bt rerun <run_id>` makes a new, stored run from the original's record: its config, period, seed and strategy name, and the M1 month and dataset versions it read where they are still stored, with only the changes the admin names (`--set`, `--from`, `--to`, `--seed`). It runs on the current code and warns for each version that differs from the original's. B1.27's "re-running with the same record gives the same result" is shown by AC-23, in tests. The new run keeps the original's strategy name **[P]**, so it counts toward that strategy's tier unless its record hash equals another run's (D-4). Why: the admin tests how one change affects a strategy and must know nothing else changed (founder, 2026-12-10); pinned data versions keep a data refetch or a new dataset version out of the comparison. Rejected: a rerun that only compares with the stored run and stores nothing — no use to the founder; rerun only in B4.17 — the founder needs it from the CLI now; refusing a rerun on a changed engine version — the admin wants the new code's result, and the warning names the change.
- **D-4** **[P]** `record_sha256` is the hash of the record without `run_id`, `created_utc`, `requester`, `app_version` and `rerun_of` (AC-13). Two runs with the same hash are the same run for tiers (BTS-1.20 "distinct") and for run reuse later (`B4.8`). Why: these fields change on every run, deploy or rerun without changing the result. Rejected: the config hash alone — runs on other periods, data snapshots or seeds would count once.
- **D-5** **[P]** A win is a trade with net USD above 0, after commission and swap; R is computed in points from the initial stop. Why: a prop trader judges by money (BTS-1.17), and points-based R needs no currency conversion (`B1-costs-margin` D-7). Rejected: wins by points — a trade that pays less than its costs would count as a win; R in USD — partial closes and costs make the risk amount unclear.
- **D-6** **[P]** The equity curve and drawdown use the closed-trade balance, one point per trade. Why: it is what the trades give without reading every bar; intrabar equity matters for challenge rules, which are `B5.6`. Rejected: mark-to-market per M1 bar — 1.8 M points for 5 years and a second pass over the bars.
- **D-7** Backups stay on the server's own disk for now: a daily `restic` repository at `BACKUP_DIR` on the host, outside the Docker volumes (founder, 2026-12-09). Moving them off the server later changes only the repository setting in the target file (for example an S3-compatible bucket), not the backup job. Why: no outside account is needed yet; `restic` keeps daily snapshots cheap through deduplication. Rejected now: an off-server bucket (skill `deploy-ops` 5.4) — the founder deferred it; plain dated copies — 7 or more full copies of the price cache. This leaves the backup lost with the server's disk until the move.
- **D-8** `ARCH-6.7` gains `./backup.sh <target>` and `./restore.sh <target> <snapshot|latest> <dir>` as companion commands. Why: a backup taken on demand and a tried restore need one command each, like the other ops scripts (ARCH-6.1, 6.7). Rejected: running `restic` by hand over SSH — no tried, repeatable restore.
- **D-9** **[P]** In B1, runs are found with `bt runs` and tiers shown with `bt tiers`; the API adds run search and tiers in `B4.1`. Why: B1 has the CLI as its only full interface; the API shape is a B4 contract (ARCH-5.1). Rejected: API endpoints now — they would be versioned before `B4-api` designs them.
- **D-10** The daily backup runs in a long-running `backup` compose service on the app image, with `restic` copied in from its official image pinned by digest. A Python loop in it starts the backup at 03:00 `Europe/Kyiv` (AC-41); the service is healthy while the loop runs. It runs as uid 10001, like the other app services, with the `db` volume mounted read-write (SQLite's backup API needs it), the run, dataset and price-cache volumes read-only, and `BACKUP_DIR` bind-mounted from the host. It is in a compose profile that is on only when the target file sets `BACKUP_DIR`; `RESTIC_PASSWORD` lives in the target file (7.4). ARCH-6.9 gains the service (founder, 2026-12-10). Why: the restart policy keeps it running after a reboot or a redeploy, `deploy.sh` ships its changes like any other service, and nothing is installed on the host. Rejected: a host systemd timer installed by `bootstrap.sh` (skill `deploy-ops` templates) — `restic` on the host, a job running as root, and changes only on a bootstrap rerun.
- **D-11** A config with an integer `costs.spread_points` is refused only when `costs.min_spread_points` is above 0, not whenever the floor is given; this changes `B1-costs-margin` AC-3 (founder, 2026-12-10). Why: the record holds the config with defaults filled in (6.17), so every fixed-spread run stores `min_spread_points: 0`, and a rerun must accept the config its own record holds (AC-56); a floor of 0 has no effect, and records already stored rerun unchanged. Rejected: leaving the floor out of the stored config when the spread is fixed — the record would no longer hold every default, and records already stored would still fail; a looser validation for reruns only — two ways to validate one config.

## 11. Open questions

_None._
