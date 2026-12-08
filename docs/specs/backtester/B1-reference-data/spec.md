# B1: Reference data: datasets, import, as-of reads, instrument specs and trading calendar

- Status: done
- Stage: `B1.7`, `B1.8`, `B1.9`, `B1.10`, `B1.11` — Done when: "the founder's first strategy runs from a JSON config on the server and gives reproducible metrics, and the run records every version it ran on."
- Supersedes: `B1-walking-skeleton` D-4 (D-9)
- Changed later: B1-market-data (2026-12-08, after this spec was done): 3.11, AC-22, 6.6, D-8

## 1. Problem and motivation

- 1.1 Strategies and the simulator need data beyond prices: instrument specs (contract size, margin, swaps), the trading calendar (closed days, the daily break), and later the CME margins and contract dates of `margin_zone_e50` (strategy README 4.3, 4.4). Nothing stores such data yet, and nothing stops a strategy from reading a value before it was known (BTS-1.15, ARCH-7.5).
- 1.2 The user is the admin (the founder), who adds data from files (BTS-1.15) and needs each run to name the data versions it read, so it can be repeated (BTS-1.10).
- 1.3 `bt run` keeps a minimal instrument table in SQLite (`B1-walking-skeleton` D-4); `B1-costs-margin` needs swaps, margin settings and tick values that change over time (B1.21, B1.22).
- 1.4 `B1-market-data` needs a trading calendar to tell gaps from closures (B1.4, BTS-1.41), and MT5 gives no session history (`docs/guides/data-sources.md` 3).

## 2. Goals

- 2.1 Datasets of three kinds (effective-dated, events, series), each declared by one definition file in the repo, with immutable versions (D-2, D-3).
- 2.2 `bt data import <dataset> <file|->` and `bt data list`, working from the caller's machine on any target (D-10).
- 2.3 A strategy config lists the datasets it reads; the strategy sees them only through as-of reads at the bar's known time, and the run record names every version it read (D-11).
- 2.4 `instrument_specs` from MT5's current values, snapshotted daily by a new `refdata` service, replacing the skeleton's instrument table (D-6, D-7, D-9).
- 2.5 `trading_calendar` inferred from the cached M1 bars by `bt data infer-calendar` (D-8).
- 2.6 Broker-specific datasets kept per broker profile, so a broker change can't silently use another broker's data (D-4).
- 2.7 This starts B1.27 (the run record names dataset versions); `B1-run-store` finishes it.

## 3. Non-goals

- 3.1 The economic calendar — moved to `agents` (D-1, A0.5, ARCH-5.5).
- 3.2 `B1.32` — the CME margins dataset, the futures contract calendar, their PDF and page conversion, and which contract counts at a given time belong to `B1-mz-e50-core` (`backtester/main-spec` row 16, strategy README 5.1); they use this spec's import and kinds.
- 3.3 `B1.21`, `B1.22`, `B1.23` — costs, margin and currency conversion from the specs as of the trade date belong to `B1-costs-margin`. Here a run reads only digits, contract size and profit currency, once per run (AC-35).
- 3.4 `B1.4` — gaps and closures in the run's data quality summary belong to `B1-market-data`, which reads `trading_calendar`.
- 3.5 `B1.16`, `B1.17` — the final config format and its JSON Schema belong to `B1-strategy-sdk`, which keeps the `datasets` field of AC-21.
- 3.6 `B1.27`, `B1.30` — the complete run record with a rerun check, and backups of the `datasets` volume, belong to `B1-run-store`.
- 3.7 `B2.9`, `B4.14` — the data view and read endpoints for datasets.
- 3.8 Fetchers for external platforms (BTS-1.15 "from external platforms") — every non-MT5 source ends as a file for `bt data import` (`B0-data-sources` D-6).
- 3.9 Early closes and intraday sessions per day — MT5 and the broker publish none (guide 3.7); `trading_calendar` holds only open or closed days and the daily break.
- 3.10 Appending to a version, and deleting or editing versions — each import is a whole dataset (D-3).
- 3.11 Refreshing `trading_calendar` automatically — the cache stores only ended months, so a daily rebuild would change something once a month (D-8). *Changed after this spec was done, by B1-market-data AC-45 (D-10), 2026-12-08: the `refdata` service rebuilds `trading_calendar` once a month ends.*
- 3.12 A commission field in `instrument_specs` — MT5 has no symbol property for it (guide 6.3); the config sets it in `B1-costs-margin`.
- 3.13 `B1.22` — leverage: it belongs to the account, not the symbol or the broker, so it is not in `instrument_specs`. `B1-costs-margin`, the first to compute margin, decides whether it comes from the run config or the account.

## 4. User stories

- 4.1 As the admin, I import a CSV of CME margins from my machine into the server with one command, so that a strategy can read the margin valid at each bar.
- 4.2 As the admin, after a broker change I run `bt data list` and see which broker datasets the new profile lacks, so that I import them before trusting a run.

## 5. Acceptance criteria

### Definitions

- **AC-1** The backtester shall read each dataset's definition from `backtester/datasets/<name>.json`, holding `name` (matching `^[a-z][a-z0-9_]{0,39}$` and the file name), `kind` (`effective_dated`, `events` or `series`), `scope` (`global` or `broker`), `description`, `key` (a list, possibly empty, of declared columns that may not be empty and are not of type `time`), `columns` (column name → `number`, `integer`, `text`, `bool` or `time`, with a trailing `?` when the column may be empty, or `{"type": "text", "values": [...]}`), and optionally `earliest_applies_before` (default `false`). (covers `B1.7`, `BTS-1.15`)
- **AC-2** The backtester shall require a non-empty `time` column `valid_from` in an `effective_dated` definition, `time` in a `series` definition, and `time` plus an optional, possibly empty `time` column `published` in an `events` definition. (covers `B1.7`)
- **AC-3** IF a definition file breaks AC-1 or AC-2, THEN every `bt data` command and `bt run` shall exit 1 with `bad dataset definition <file>: <reason>`. (covers `B1.7`)
- **AC-4** IF a committed definition file breaks AC-1 or AC-2, THEN `./check.sh` shall fail. (covers `B1.7`)

### Import

- **AC-5** WHEN `bt data import <dataset> <file>` runs with a file that passes AC-8, `bt data import` shall store it as the dataset's next version `v<n>`, numbered from 1 per dataset and, for scope `broker`, per broker profile, print `imported <dataset> v<n>: <rows> rows, <first> – <last>` (with ` for <profile>` after `v<n>` for scope `broker`) and exit 0. (covers `B1.9`, `BTS-1.15`)
- **AC-6** WHERE the file argument is `-`, `bt data import` shall read the file from stdin, so that `./bt.sh <target> data import <dataset> - < <file>` imports a file from the caller's machine (D-10). (covers `B1.9`)
- **AC-7** The `bt data import` command shall read a file that starts with the bytes `PAR1` as Parquet, and any other file as UTF-8 CSV, with or without a byte order mark, with a header row, comma separators, standard CSV quoting and `.` as the decimal mark. (covers `B1.9`)
- **AC-47** The `bt data import` command shall accept in a CSV field: for `bool` only `true` or `false`; for `integer` digits with an optional sign (`3.0` is refused); for `number` a decimal or exponent form (`1e-5`), never `nan` or `inf`; for `time` ISO 8601 with `Z` or `±HH:MM`, seconds and a fraction optional; and an empty field as no value. In a Parquet file it shall accept the matching native types (a `time` as a timestamp with a time zone) or the same text forms. (covers `B1.9`)
- **AC-8** IF the file has a column the definition lacks, lacks a column that may not be empty, has a value of the wrong type, an empty value in a column that may not be empty, a NaN or infinite number, a `text` value outside its `values`, a time without a UTC offset or `Z`, two rows with the same key and time, or no rows, THEN `bt data import` shall exit 1, print up to 10 **[P]** lines `<source>:<row>: <column>: <message>` (source is the file name or `stdin`, row the data row counted from 1), then `… and <n> more` when there are more, and store no version. (covers `B1.9`)
- **AC-9** IF the dataset has no definition, THEN `bt data import` shall exit 1 with `unknown dataset: <name>; known: <names>`. (covers `B1.9`)
- **AC-10** IF the file is larger than 200 MB **[P]** (1 MB = 1,000,000 bytes), THEN `bt data import` shall exit 1 with `file too large: <size> MB > 200 MB`, the size with one decimal rounded up (`200.1 MB`), and parse nothing; from stdin it reads to the end, counting the bytes and keeping none past 200 MB, so the size is exact. (covers `B1.9`)
- **AC-11** WHEN `bt data import`, `bt data snapshot-specs` or `bt data infer-calendar` produces rows equal to the latest version's rows under a definition equal to that version's copy (AC-13), the command shall store no version, print `unchanged: <dataset> v<n>` and exit 0. (covers `B1.9`)
- **AC-12** The `bt data` commands shall store every time as UTC and the rows sorted by key, then time, so that the same rows in any order and with any UTC offsets give the same stored rows and the same SHA-256. (covers `B1.9`)
- **AC-13** WHEN a version is stored, the backtester shall keep with its rows: a copy of the definition, the source name, the SHA-256 of the source bytes, the SHA-256 of the stored rows, the row count, the first and last time, the import time (UTC) and, for scope `broker`, the profile. (covers `B1.7`, `B1.9`)
- **AC-48** The as-of view and `bt data list` shall read each version with the definition copy stored with it, never with the current definition file. (covers `B1.7`)
- **AC-14** The `bt` CLI shall offer no command that changes or deletes a stored version (D-3). (covers `B1.7`)
- **AC-15** IF two imports of one dataset run at once, THEN `bt data import` shall give each its own version number, and neither shall change the other's version. (covers `B1.9`)
- **AC-16** WHERE the dataset's scope is `broker`, `bt data import` shall store the version for the profile named by `--profile <id>`, or, without it, for the profile of the account in `MT5_LOGIN` and `MT5_SERVER`, found as `bt run` finds it (`B1-walking-skeleton` D-3), with no terminal request (D-4). (covers `B1.9`)
- **AC-17** IF `--profile` names no file in `brokers/`, or is given for a dataset of scope `global`, THEN `bt data import` shall exit 1 with `unknown broker profile: <id>` or `<dataset> is global; --profile does not apply`. (covers `B1.9`)

### Listing

- **AC-18** WHEN `bt data list` runs, it shall print one line per dataset, and per profile for scope `broker`, as `<name> <kind> <profile or global> v<n>: <rows> rows, <first> – <last>, imported <time>` for its latest version (`instrument_specs effective_dated metaquotes-demo v3: 3 rows, …`), or `<name> <kind> <profile or global>: no versions`. A `broker` dataset with no version for the current account's profile gets that line too. (covers `B1.7`, `BTS-1.15`)
- **AC-19** WHEN `bt data list <dataset>` runs, it shall print one line per version, newest first, in the form of AC-18 followed by `, source <source name>`. (covers `B1.7`)
- **AC-20** The `bt data` commands shall show times in the person's local time zone with the UTC offset (`B1-walking-skeleton` AC-40). (covers `B1.7`)

### Configs and as-of reads

- **AC-21** WHERE a config has `datasets`, a list of dataset names each optionally pinned as `<name>@<n>`, `bt run` shall give the strategy as-of reads of those datasets only: the pinned version, or the latest version when the run starts (D-11). (covers `B1.11`, `BTS-1.15`)
- **AC-49** The strategy context shall offer `dataset(<name>)`, a view with `row(*key)`, which returns a dict of column → value (times as UTC datetimes) or `None` (AC-24, AC-25), and `events(start, end)`, which returns the events of AC-26 with `start ≤ time < end`. `B1-strategy-sdk` may rename them (3.5). (covers `B1.11`)
- **AC-50** IF a config lists one dataset twice (`a` and `a@2`), THEN `bt run` shall exit 1 with `<config>: datasets: <name> is listed twice` before it requests any bars. (covers `B1.11`)
- **AC-22** IF a listed dataset has no definition, no version, no version for the run's broker profile, or not the pinned version, THEN `bt run` shall exit 1 with `unknown dataset: <name>`, `dataset <name> has no versions; import it with bt data import`, `dataset <name> has no version for broker profile <id>`, or `dataset <name> has no version <n>`, before it requests any bars. (covers `B1.11`) *Changed after this spec was done, by B1-market-data AC-43, AC-44 (D-11), 2026-12-08: for a dataset with no version, or none for the profile, the text ends with `; run bt data infer-calendar` for `trading_calendar` and `; import it with bt data import` for imported datasets; `bt run` needs a `trading_calendar` version even when the config does not list it.*
- **AC-23** The as-of view shall read every dataset at the bar's known time: its open time plus its timeframe's length (`backtester/main-spec` 3.1.3). (covers `B1.11`, `ARCH-7.5`)
- **AC-24** WHEN the strategy reads an `effective_dated` or `series` dataset for a key at time `t`, the as-of view shall return the row with that key and the latest `valid_from` or `time` not after `t`, or no value when there is none. (covers `B1.7`, `B1.11`)
- **AC-25** WHERE a definition sets `earliest_applies_before`, WHEN a read at `t` finds no row for its key at or before `t`, the as-of view shall return that key's earliest row (D-6). (covers `B1.8`)
- **AC-26** WHEN the strategy asks an `events` dataset for the events whose `time` falls in a range `[start, end)`, the as-of view shall return those whose `published` is empty or not after the bar's known time, including events whose `time` is later. (covers `B1.7`, `B1.11`)
- **AC-27** WHEN a dataset gains rows whose times are after `t` in a newer version, the as-of reads of every bar whose known time is up to `t` shall return the same values with that version as with the older one. (covers `B1.11`, `ARCH-7.5`)
- **AC-28** IF the strategy reads a dataset its config does not list, THEN `bt run` shall exit 1 with `strategy <type> failed at <bar time>: dataset <name> is not listed in the config` and write no run folder. (covers `B1.11`)
- **AC-29** The run's `record.json` shall hold, for every dataset the run read (those listed and `instrument_specs`), its name, its profile or `global`, its version, the SHA-256 of its rows and whether any read returned a row through AC-25. (covers `B1.11`, `BTS-1.15`)
- **AC-30** WHEN the same config, period and seed run twice with the same dataset versions, the two runs' `trades.parquet` and `metrics.json` shall be byte-identical. (covers `B1.11`)
- **AC-31** WHEN a listed dataset version's first time is after the run's start, or, for a `series` or `events` dataset, its last time is before the run's end (D-14), `bt run` shall print `warning: dataset <name> v<n> covers <first> – <last>, not the whole run period` and go on; for a dataset with `earliest_applies_before`, a start after the run's start prints `note: dataset <name> v<n> starts <first>; earlier bars use its earliest values` instead. (covers `B1.11`, `B1.8`)

### Instrument specs

- **AC-32** The `instrument_specs` definition shall be `effective_dated`, scope `broker`, key `symbol`, `earliest_applies_before: true`, with the columns `symbol`, `valid_from`, `digits`, `contract_size`, `currency_base`, `currency_profit`, `currency_margin`, `calc_mode`, `margin_initial`, `margin_maintenance`, `margin_hedged`, `tick_size`, `tick_value`, `swap_mode`, `swap_long`, `swap_short`, `swap_rollover3days`, `volume_min` and `volume_step`, named after MT5's symbol properties. (covers `B1.7`, `B1.8`, `BTS-1.27`)
- **AC-33** The bridge's `symbols` operation shall return the AC-32 symbol properties of each known symbol. (covers `B1.8`)
- **AC-34** WHEN `bt data snapshot-specs` runs and a value of a profile symbol differs from that symbol's latest row, or the profile has no version yet, `bt data snapshot-specs` shall store a new version holding the previous version's rows plus one row per changed or new symbol with `valid_from` set to the snapshot time (UTC), after the account check of ARCH-3.10, and print the line of AC-5. (covers `B1.8`, `B1.10`, `BTS-1.27`)
- **AC-51** IF the terminal does not know a profile symbol, THEN `bt data snapshot-specs`, and `bt run` taking the snapshot of AC-36, shall exit 1 with `unknown symbol: <name>` and store no version. (covers `B1.8`)
- **AC-35** WHEN `bt run` starts, it shall take its symbol's digits, contract size and profit currency from the `instrument_specs` row the as-of view returns at its first bar's known time (AC-24, AC-25). (covers `B1.8`)
- **AC-36** IF the run's profile has no `instrument_specs` row for its symbol, THEN `bt run` shall take a snapshot as in AC-34 before it reads any bars. (covers `B1.8`)
- **AC-37** WHEN `bt` opens the SQLite database, it shall drop the `instruments` table if present (D-9). (covers `B1.8`)
- **AC-38** WHILE the `refdata` service runs, it shall run `bt data snapshot-specs` every day at 00:30 UTC **[P]**, and at start when no snapshot has succeeded on the current UTC day (D-7). (covers `B1.10`)
- **AC-39** IF a `refdata` snapshot fails, the bridge being unavailable or its answer malformed (AC-54) included, THEN the service shall log one JSON line with the error and retry every 15 min **[P]** until one succeeds that UTC day. (covers `B1.10`)
- **AC-54** IF the bridge's `symbols` answer is not a list of symbol entries, or an entry lacks a field AC-33 requires (a bridge older than the app), THEN `bt data snapshot-specs`, and `bt run` taking the snapshot of AC-36, shall exit 1 with `MT5 bridge sent an unexpected answer: symbols` and store no version. (covers `B1.8`, `B1.10`)
- **AC-52** WHILE the `refdata` service runs, its health check shall report healthy only when a snapshot of the profile of the target's account succeeded within the last 25 h (D-13). (covers `B1.10`, `ARCH-2.5`)

### Trading calendar

- **AC-40** The `trading_calendar` definition shall be `effective_dated`, scope `broker`, key `symbol`, with the columns `symbol`, `valid_from` (the start of a broker day, UTC), `status` (`open`, `closed` or `unknown`), `break_start` and `break_end` (UTC times, possibly empty). (covers `B1.7`)
- **AC-41** WHEN `bt data infer-calendar` runs, it shall read the M1 bars of every symbol of the account's broker profile through the price cache, fetching through the bridge only the ended M1 cache periods the cache lacks (`B1-walking-skeleton` D-7), and store a `trading_calendar` version for the profile with one row per symbol and broker day, from the symbol's first M1 day (AC-53) to the last day of its last ended M1 cache period (D-8). (covers `B1.7`)
- **AC-53** WHEN `bt data infer-calendar` runs for a symbol with no `trading_calendar` row in the profile's latest version, it shall request ended M1 cache periods from the newest back to the first that returns no bars, then find that period's oldest bar by halving the start of the requested range (D-12); WHERE the latest version has rows for the symbol, it shall request no period before the one holding its first row. (covers `B1.7`, `ARCH-3.6`)
- **AC-42** The `bt data infer-calendar` command shall set `status` to `unknown` for days before the symbol's first broker day with at least 60 **[P]** M1 bars, `closed` for a later day with no M1 bar (weekends included), and `open` otherwise (guide 1.5, 3.2). (covers `B1.7`)
- **AC-43** WHEN a Monday to Thursday is `open` and so is the next day, `bt data infer-calendar` shall set its `break_start` and `break_end` to the start of the longest run of at least 30 missing minutes between 20:00 that day and 03:00 the next day in broker server time, and to the open time of the first bar after it, in UTC; with no such run, both stay empty (guide 3.2). Only minutes inside that window count (a hole from 19:50 starts at 20:00), of two equal runs the earlier wins, and `break_end` may fall after 03:00. (covers `B1.7`)

### Deploy

- **AC-44** WHEN `./deploy.sh <target>` exits 0, the `refdata` service shall be running with the `datasets` volume, and within 10 min **[P]** `instrument_specs` shall have a version for the profile of the target's account. (covers `B1.10`, `ARCH-2.5`)
- **AC-45** WHEN `./deploy.sh <target>` runs again, every stored dataset version shall remain unchanged. (covers `B1.9`)
- **AC-46** WHEN `./deploy.sh server` has exited 0, `./bt.sh server data infer-calendar` shall exit 0, and `./bt.sh server data list` shall then show versions of `instrument_specs` and `trading_calendar` for the server account's profile. (covers `B1.7`, `ARCH-2.5`)

## 6. Edge cases

- 6.1 A broker change → the new profile has no `broker` dataset versions; `bt data list` shows `no versions` (AC-18), a run that lists one stops (AC-22), and the admin re-imports per guide (D-4).
- 6.2 A whole-day outage on all symbols → `closed`, since an outage can't be told from a holiday with these sources (guide 3.7).
- 6.3 An early close on a holiday eve → `open`, with that day's break if any (3.9).
- 6.4 XAUUSD's break moves by 1 h in the DST gap weeks → each day keeps its own break (AC-43).
- 6.5 FX days with only short rollover holes → no break (AC-43; guide 3.4).
- 6.6 A run reaching into the current M1 month → `trading_calendar` ends before it, with no AC-31 warning (D-14); reads after its last day return that day's row (AC-24). **[P]** `B1-market-data`, which reads it, treats days after the version's last time as `unknown`. *Changed after this spec was done, by B1-market-data AC-40 (D-9), 2026-12-08: a strategy's read for a day after the calendar version's last day returns `status: unknown` with an empty break, not that day's row.*
- 6.7 A symbol whose `tick_value` follows its price (profit not in the account currency) → a new `instrument_specs` version on most days; harmless.
- 6.8 A symbol removed from the profile → its rows stay; no new rows for it.
- 6.9 `refdata` snapshots while `bt run` reads → the run keeps the version it resolved at start (AC-21).
- 6.10 The bridge is down when `bt run` needs a snapshot (AC-36) → the bridge client's `MT5 bridge unavailable` text, exit 1, no run folder.
- 6.11 A date without a time (`2024-10-04`) in a time column → refused as a time without an offset (AC-8).
- 6.12 An empty stdin → `no rows` (AC-8).
- 6.13 A definition file edited after versions exist → older versions are still read with their own definition copy (AC-48); importing the same file again makes a new version under the new definition (AC-11).
- 6.14 The bridge is down during a deploy → `refdata` stays unhealthy and `./deploy.sh` fails after its wait (AC-52, D-13).
- 6.15 A hole of a whole month inside a symbol's history → the first run of `bt data infer-calendar` takes it for the start of the history (AC-53); none is known for the profile's symbols (guide 1.4).
- 6.16 A bridge older than the app, whose `symbols` answer lacks the AC-32 properties → each `refdata` attempt fails with AC-54's text and is retried (AC-39); the service stays up and turns unhealthy after 25 h (AC-52).

## 7. Non-functional requirements

- 7.1 Performance **[P]**: importing 1,000,000 CSV rows takes under 60 s on the server; one as-of read costs O(log n), and a 5-year M1 run that reads one dataset value per bar takes at most 10 % longer than without. Measured once on a real run and reported, not a timing test.
- 7.2 Load on the terminal: `refdata` makes 2 bridge requests a day; `bt data infer-calendar` requests only missing ended M1 periods, one at a time, plus the one-time search for each symbol's first bar (AC-53, ARCH-3.6).
- 7.3 Memory **[P]**: `bt data infer-calendar` works one symbol and cache period at a time and stays under 1 GiB.
- 7.4 Observability: `refdata` logs one JSON line per snapshot attempt with its outcome (`backtester/main-spec` 4.8.1).

## 8. Inputs (provenance)

- 8.1 Dataset definitions — [deterministic: `backtester/datasets/*.json` in the repo]
- 8.2 Imported files — [deterministic: files the admin provides]
- 8.3 Instrument specs — [external: MT5 terminal through the bridge, 1 `account` and 1 `symbols` request per snapshot: daily from `refdata`, and per `bt data snapshot-specs` or AC-36]
- 8.4 M1 bars for the trading calendar — [external: MT5 terminal through the bridge, about 1 request per missing ended month per symbol, plus about 16 per symbol once to find its first bar (AC-53); about 1,400 on the first run for the 3 profile symbols, then a few per month]
- 8.5 Price cache, account-to-profile catalogue, broker profiles, engine, strategy context and run record — [reused: `B1-walking-skeleton` D-3, D-7]
- 8.6 Inference rules for the trading calendar — [reused: `docs/guides/data-sources.md` 3.2]

## 9. Untrusted inputs

- 9.1 Imported files, CSV or Parquet, possibly downloaded from the web → size-capped (AC-10) and parsed only against the definition's columns and types (AC-8); text values are data, never instructions: never run, followed or shown unescaped (printed through the bridge client's control-character cleaning).
- 9.2 Broker strings from the bridge (currency names) → cleaned as in `B0-mt5-bridge` 9.1 and stored as text.

## 10. Decisions

- **D-1** The economic calendar is not a `backtester` dataset (founder, 2026-12-08). `agents` picks its source and owns it; the stage item moved to A0.5 (ARCH-5.5). A strategy that needs past events later imports them as an `events` dataset, and its spec picks their source. Why: every current use is in `agents` (BIZ-4.1–4.3) and no strategy is known to need it. Rejected: `backtester` owns and serves it — a fetcher and API for data no `backtester` feature uses. This changes `B0-data-sources` 3.3.
- **D-2** **[P]** Each dataset is declared by one JSON definition file in `backtester/datasets/` (AC-1); adding a dataset needs no code. Why: the admin adds data from files (BTS-1.15), and series such as VIX then need only a definition and a file. Rejected: a pydantic schema per dataset — a code change for every dataset.
- **D-3** **[P]** A version is the whole dataset, never changed or deleted; an import whose rows equal the latest version's makes none (AC-11, AC-14). Why: runs name versions (BTS-1.10), and whole versions keep as-of reads simple. Rejected: append imports — a version would depend on its whole history of imports.
- **D-4** Datasets have a scope, `global` or `broker`; a `broker` dataset keeps separate versions per broker profile, and after a broker change every `broker` dataset is imported or rebuilt for the new profile (founder, 2026-12-08). `implement` adds this step to `docs/guides/data-sources.md`. Why: specs and sessions belong to one broker, and an import replaces a whole dataset, so mixing brokers would overwrite one with the other. Rejected: one dataset with a broker column — every import must then carry every broker's rows.
- **D-5** **[P]** Every time in an imported file carries a UTC offset or `Z`; stored times are UTC (AC-8, AC-12). Why: no code guesses a zone (ARCH-7.6). Rejected: a zone per definition — one more setting to get wrong.
- **D-6** `instrument_specs` holds MT5's current values, and its earliest row also applies before its own date (`earliest_applies_before`); runs record when they used it (AC-25, AC-29). This is the only exception to ARCH-7.5; `implement` adds it to ARCH-7.5. Why: B1.8 and `B0-data-sources` D-2 use today's specs for every period, and the snapshot starts now. Rejected: no value before the first snapshot — no run before today could compute anything.
- **D-7** **[P]** A `refdata` compose service, from the app image, runs the daily specs snapshot (AC-38); a `datasets` volume holds the versions, mounted in `app` and `refdata`. `implement` adds the service to ARCH-6.9 and the volume to ARCH-6.6. Why: B1.10 builds the history on its own, and the server holds no repo for a host cron job (ARCH-6.5). Rejected: host cron — no repo or `bt.sh` on the server; snapshots in `api` — it mounts its volumes read-only; snapshots during `bt run` — a cached run would need the terminal (ARCH-3.10).
- **D-8** **[P]** `trading_calendar` is inferred from cached M1 bars by `bt data infer-calendar`, run by the admin (AC-41–AC-43). Why: the source `B0-data-sources` chose (guide 3.1), and the price cache holds only ended months, so a daily job would change it once a month. Rejected: the terminal's session schedule — today only (guide 3.5). *Replaced in part by B1-market-data D-10, 2026-12-08: the `refdata` service runs the rebuild once a month ends; the admin may still run it.*
- **D-9** `instrument_specs` replaces the SQLite `instruments` table of `B1-walking-skeleton` D-4 (AC-35–AC-37). Why: D-4 said this spec would replace it, and one source of specs avoids two that disagree.
- **D-10** **[P]** `bt data import` reads a file from stdin with `-` and detects its format from its first bytes (AC-6, AC-7). Why: `bt` runs in a container on the target, which can't see a file on the caller's machine; stdin passes through `./bt.sh` and Docker contexts. Rejected: copying files to the server first — one more manual step per import.
- **D-11** **[P]** A config lists datasets by name, optionally pinned as `<name>@<n>`; unpinned means the latest version at run start, and the record names the version read (AC-21, AC-29). Why: new data is used by default, and any run can still be repeated from its record (BTS-1.10). Rejected: always pinned — every import would mean editing configs.
- **D-12** `bt data infer-calendar` finds a symbol's first M1 bar once, by halving the start of the first empty month's range, and later runs start from the previous version's first day (AC-53) (founder, 2026-12-08). Why: the terminal returns nothing for a range that starts before its history (`backtester/INSIGHTS.md`, 2026-12-06), so monthly requests alone lose the first partial month (XAUUSD 2004-06-11 to 06-30), and repeating the search would cost about 16 requests per symbol on every run. Rejected: losing the first partial month — the calendar would not start at the first M1 day; finding the oldest bar on every run — load on the one terminal (ARCH-3.6).
- **D-13** `refdata` is healthy only after a snapshot succeeded within 25 h (AC-52), so `./deploy.sh --wait` waits for the first snapshot (founder, 2026-12-08). Why: every long-running service checks its job, not its process (`deploy-ops` 2.1, 2.3), and AC-44 then holds when the deploy exits. Rejected: healthy while the loop runs — a service that never snapshots would pass.
- **D-14** AC-31's "last time before the run's end" warning applies only to `series` and `events` datasets; the "first time after the run's start" warning applies to every kind (founder, 2026-12-08). Why: an `effective_dated` row stays valid until a newer row replaces it, so a last row before the run's end is normal, and the warning would fire on almost every run. Rejected: dropping the end warning for every kind — a `series` that stops early would no longer be flagged; for `effective_dated`, warning when the version was imported before the run's end — `instrument_specs` is snapshotted daily, so recent runs would still warn often, and it adds a rule to explain.

## 11. Open questions

_None._
