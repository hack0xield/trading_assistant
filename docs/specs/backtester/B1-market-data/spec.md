# B1: Market data: bars from M1, versioned cache, data quality and short history

- Status: done
- Stage: `B1.1`, `B1.2`, `B1.3`, `B1.4`, `B1.5`, `B1.6`, `B1.31` — Done when: "the founder's first strategy runs from a JSON config on the server and gives reproducible metrics, and the run records every version it ran on."
- Supersedes: `backtester/main-spec` D-13 in part: the broker-bar fallback (D-1); `B1-walking-skeleton` D-7 in part: cache files for timeframes above M1 (D-3); `B1-reference-data` 6.6: calendar reads after its last day (D-9); `B1-reference-data` D-8 in part and 3.11: who rebuilds the calendar (D-10); `B1-reference-data` AC-22 in part: the hint for a dataset with no version (D-11)
- Changed later: B1-strategy-sdk (2026-12-08, after this spec was done): 3.8, AC-22
- Changed later: server upgrade (founder, 2026-12-26, after this spec was done): 11.1

## 1. Problem and motivation

- 1.1 `bt run` reads a timeframe's own broker bars, so H1, H4 and D1 runs can disagree with each other and with the M1 bars that fills will use (`backtester/main-spec` D-13, 4.5.3).
- 1.2 A cached month is fetched once and kept forever. A month fetched while the terminal was still downloading history stays short with no way to fix it (`docs/guides/data-sources.md` 1.3), and a run names no data version (B1.6, BTS-1.10).
- 1.3 A run silently uses whatever bars exist: it does not say when the period starts before the history (BTS-1.16), when FX before 1999 holds only one bar a day (guide 1.5), or when the bars have holes or broken prices (B1.4).
- 1.4 The user is the admin (the founder), who runs `bt run` from the CLI and must trust that a result comes from the data asked for. The trader and the assistant get the same checks through the API later (B4.11).

## 2. Goals

- 2.1 Every timeframe above M1 is built from cached M1 bars, aligned to broker server time; only M1 is cached (D-1, D-2, D-3).
- 2.2 Cached months have immutable versions; `bt data refetch` re-downloads months and stores a new version only when the bars changed; each run records the month versions it read as its data snapshot (D-4, D-5).
- 2.3 `bt run` stops on short history unless `--accept-short-history` is given, with history start taken from the trading calendar (D-6, D-7).
- 2.4 Each run stores a data quality summary (gaps, missing sessions, outliers) in `quality.json` and prints one warning line; quality never stops a run and no bar is ever changed (D-8).
- 2.5 A strategy never reads a calendar day the calendar does not cover as a real day: such days read as `unknown` (D-9).
- 2.6 The `refdata` service keeps `trading_calendar` up to the last ended month, so no admin step is needed each month (D-10).
- 2.7 Deployed: the checks work on the server (AC-37–AC-39, AC-47).

## 3. Non-goals

- 3.1 The broker-bar fallback of `backtester/main-spec` D-13 for ranges M1 lacks — on `MetaQuotes-Demo` M1 reaches as far back as D1 (guide 1.4), so it would never run; moved to `backtester/main-spec` 8.6.7 (founder, 2026-12-08, D-1).
- 3.2 The API field for short-history confirmation — `B4-api` owns `B4.11`.
- 3.3 Showing quality, coverage and gaps in the UI — `B2-run-panels` owns `B2.5` and `B2.9`; they read `quality.json` and the cache.
- 3.4 The complete run record, the rerun check and reading a run's pinned month versions instead of the latest — `B1-run-store` owns `B1.27`; run reuse is `B4.8`.
- 3.5 Re-downloading prices on their own, a scheduled price sync and a prefetch command — `bt data infer-calendar`, run monthly by `refdata` (D-10), already fetches every ended M1 month of the profile's symbols (`B1-reference-data` AC-41); re-downloads are manual (D-5). The monthly calendar rebuild is in scope (AC-45).
- 3.6 Cleaning, filling or dropping bars — the data is shown as the broker gives it (D-8).
- 3.7 Telling a holiday from a data hole across symbols — the admin reads the list of closed weekdays (AC-28).
- 3.8 Multi-symbol runs and runs on several timeframes — `B1-strategy-sdk` owns `B1.15`; this spec checks one symbol per run. *Changed after this spec was done, by B1-strategy-sdk 3.1 (D-1), 2026-12-08: multi-symbol runs moved to B5.8.*
- 3.9 Deleting the H1 and other year files earlier runs cached — they stay on disk unused (6.8).
- 3.10 Ticks — `B5.3`.

## 4. User stories

- 4.1 As the admin, I run EURUSD H1 from 1995 and `bt run` stops and tells me that intraday history starts in 1999, so I don't trust a backtest on one bar a day.
- 4.2 As the admin, after a fresh terminal volume I run `bt data refetch` over the months I cached first, so that any month cached short is replaced by a new version and later runs name it.

## 5. Acceptance criteria

### Bars from M1

- **AC-1** WHEN `bt run` runs a config whose timeframe is above M1, `bt run` shall build its bars from the cached M1 bars of the run's period and request no bars of that timeframe from the bridge (D-1). (covers `B1.1`, `ARCH-3.6`)
- **AC-2** The bar builder shall group M1 bars into periods of the timeframe counted from 00:00 broker server time (D1 at 00:00, H4 at 00:00, 04:00, …, M5 to H1 at multiples of their length), and give each built bar the period's start in UTC as its open time, the first open, the highest high, the lowest low, the last close, the sum of the tick volumes and the lowest spread (D-2). (covers `B1.1`, `B1.2`)
- **AC-3** IF a period of the timeframe holds no M1 bar, THEN the bar builder shall make no bar for it. (covers `B1.1`)
- **AC-4** WHEN the broker server time zone changes its UTC offset, the bar builder shall start each D1 and H4 bar at its server-time boundary, so that `MetaQuotes-Demo` D1 bars open at 22:00 UTC in winter and 21:00 UTC in summer. (covers `B1.2`)
- **AC-5** WHEN the `mt5` test builds the H1, H4 and D1 bars of EURUSD, GBPUSD and XAUUSD for the broker days of the last ended month from M1 and reads the broker's own bars for those days, each built bar shall equal one broker bar in open time, open, high, low, close and tick volume, and each broker bar shall have a built bar. (covers `B1.1`, `B1.2`)

### Cache and symbols

- **AC-6** The price cache shall store only M1 bars, in one file per broker profile, plain symbol, ended UTC month and version, with open times in UTC as the bridge client converted them (D-3). (covers `B1.1`, `B1.2`, `BTS-1.27`)
- **AC-7** The `bt` commands shall take plain symbols from configs and arguments, use them in the cache, run records and datasets, and pass the broker name from the profile's `symbols` map only to the bridge. (covers `B1.3`, `BTS-1.28`)
- **AC-8** IF the symbol given to `bt data refetch` is not a plain symbol of the account's broker profile, THEN `bt data refetch` shall exit 1 with `<symbol> is not in broker profile <id>` and make no bridge request. (covers `B1.3`)

### Versions and snapshots

- **AC-9** WHEN a command stores a month that has no stored version, it shall store it as `v1`; a month file cached before this spec shall be read as `v1`. (covers `B1.6`)
- **AC-10** WHEN `bt data refetch <symbol> --from <YYYY-MM> --to <YYYY-MM>` runs, it shall request each ended M1 month of that range from the bridge once, oldest first, store the answer as the month's next version only when its bars' SHA-256 differs from the latest version's, print one line per month, `new <symbol> M1 <month>: v1, <n> bars`, `changed <symbol> M1 <month>: v<n>, <old> → <new> bars` or `unchanged <symbol> M1 <month>: v<n>`, and exit 0 (D-5). (covers `B1.6`, `BTS-1.27`)
- **AC-11** IF the bridge returns no bars for a month during `bt data refetch`, THEN `bt data refetch` shall store nothing for it and print `empty answer for <symbol> M1 <month>; kept v<n>`, or `; nothing stored` when the month has no version. (covers `B1.6`)
- **AC-12** IF `--from` or `--to` is not a `YYYY-MM` month, `--from` is after `--to`, or the range holds no ended month, THEN `bt data refetch` shall exit 1 with `bad month: <value>`, `--from is after --to` or `no ended month from <from> to <to>`, and make no bridge request. (covers `B1.6`)
- **AC-13** IF the account the bridge reports differs from `MT5_LOGIN` and `MT5_SERVER`, THEN `bt data refetch` shall exit 1 with the text of `B1-walking-skeleton` AC-13 before it requests any bars. (covers `B1.6`, `ARCH-3.10`)
- **AC-14** The `bt` CLI shall offer no command that changes or deletes a stored month version, and no command shall overwrite one. (covers `B1.6`)
- **AC-15** IF two commands store a version of the same month at the same time, THEN each shall get its own version number and neither shall change the other's file. (covers `B1.6`)
- **AC-16** WHEN `bt run` or `bt data infer-calendar` reads a stored month, it shall read the month's latest version. (covers `B1.6`)
- **AC-17** WHEN a run finishes, its `record.json` shall hold `data_snapshot` with `months`, one entry per M1 month the run read with its month, version, the SHA-256 of its bars and `stored: true`, or for a month that has not ended version `null`, the SHA-256 of the bars fetched and `stored: false`; and `id`, the SHA-256 of `months` as canonical JSON (D-4). (covers `B1.6`, `BTS-1.10`)
- **AC-49** IF the bridge returns no bars for an ended month the run reads, THEN the month's `data_snapshot` entry shall hold version `null`, the SHA-256 of no bars and `stored: false`. (covers `B1.6`, `BTS-1.10`)
- **AC-18** WHEN two runs read the same months in the same versions, their `data_snapshot.id` shall be equal, and IF any month's version or bars differ, THEN the two ids shall differ. (covers `B1.6`, `BTS-1.10`)

### Trading calendar and short history

- **AC-19** IF the `trading_calendar` version the run reads (the one the config lists, else the latest for the profile) has no row for the run's symbol, THEN `bt run` shall exit 1 with `dataset trading_calendar has no rows for <symbol> in broker profile <id>; run bt data infer-calendar` before it requests any bars (D-6). (covers `B1.4`, `B1.5`)
- **AC-20** The run's `record.json` shall name the `trading_calendar` version it read among its datasets (`B1-reference-data` AC-29). (covers `B1.4`, `BTS-1.10`)
- **AC-21** The `bt run` command shall take as the symbol's history start the `valid_from` of its first `trading_calendar` row for D1, and of its first row whose status is not `unknown` for every timeframe below D1 (D-7). (covers `B1.5`, `BTS-1.16`)
- **AC-22** IF the run's start is before the history start and `--accept-short-history` is not given, THEN `bt run` shall print `short history: <symbol> <timeframe> starts <history start>, after the run's start <run start>; available from <history start>. Add --accept-short-history to run from <history start>` to stderr, with `<history start>` and `<run start>` as broker dates `YYYY-MM-DD`, request no bars, write no run folder and exit 3. (covers `B1.5`, `B1.31`, `BTS-1.16`) *Changed after this spec was done, by B1-strategy-sdk AC-23 (D-3), 2026-12-08: with several timeframes, `<timeframe>` and the history start are those of the run's lowest timeframe.*
- **AC-23** WHERE `--accept-short-history` is given, WHEN the run's start is before the history start, `bt run` shall run on the broker days from the history start to `--to`, show that period in `record.json` and the run summary, print `warning: short history accepted: running from <history start>` (a broker date `YYYY-MM-DD`) to stderr, and request no M1 month that ends before the history start. (covers `B1.5`, `B1.31`, `BTS-1.16`)
- **AC-24** WHEN a run with accepted short history finishes, its `quality.json` shall hold `short_history` as `{"requested_start_utc", "history_start_utc", "accepted": true}`, the requested start and the history start in UTC, and `null` for a run whose start is not before the history start. (covers `B1.5`, `B1.4`)

### Data quality

- **AC-25** WHEN `bt run` has read the bars of its period, it shall check the M1 bars of that period against the run's `trading_calendar` version and write the result to `runs/<run_id>/quality.json` (D-8). (covers `B1.4`)
- **AC-26** The quality check shall count as a gap each run of 30 or more consecutive minutes with no M1 bar on a broker day the calendar marks `open`, not counting minutes inside that day's or the previous day's daily break, and not counting a run that touches the start or the end of the period of open days around it (the hole before a closed day or after one). (covers `B1.4`, `BTS-1.41`)
- **AC-48** The quality check shall not treat the start or end of the checked range as the start or end of a period of open days: a hole the range cuts is a gap under AC-26 when 30 or more of its minutes lie inside the range. (covers `B1.4`, `BTS-1.41`)
- **AC-27** The quality check shall not count as a gap any minute of a day the calendar marks `closed` or `unknown`, or of a day after the calendar version's last day. (covers `B1.4`, `BTS-1.41`)
- **AC-28** The quality check shall list as missing sessions the weekdays (Monday to Friday) in the period that the calendar marks `closed`. (covers `B1.4`)
- **AC-29** The quality check shall flag as an outlier each M1 bar with a price of 0 or below, a high below its open or close, or a low above its open or close (`invalid`), and each M1 bar whose high minus low is more than 25 **[P]** times the median high minus low of the symbol's M1 bars on that broker day (`range`), checking `range` only on broker days whose median high minus low is above 0. (covers `B1.4`)
- **AC-30** The `quality.json` file shall hold the checked range (UTC), the `trading_calendar` version, the number of `open`, `closed` and `unknown` days and of days after the calendar's last day, the gaps with start, end (UTC) and minutes, the missing sessions as broker dates, the outliers with open time (UTC) and reason, and `short_history` (AC-24). (covers `B1.4`)
- **AC-31** WHEN the quality check finds a gap, a missing session, an outlier, an `unknown` day or a day after the calendar's last day, `bt run` shall print one line to stderr, `warning: data quality: <g> gaps, longest <h> h from <time>; <o> outlier bars; <s> missing sessions; <u> unknown days; <a> days after the calendar; details in quality.json`, before the run summary, with `<h>` in hours to one decimal, `<time>` the longest gap's start as `YYYY-MM-DD HH:MM ±HH:MM` in the zone of `B1-walking-skeleton` AC-40, and `0 gaps;` in place of `<g> gaps, longest <h> h from <time>;` when there is no gap; with none of these issues, it shall print no quality line. (covers `B1.4`, `B1.31`)
- **AC-32** IF the quality check finds any issue, THEN `bt run` shall still run and store the run, and shall not change, drop or add any bar (D-8). (covers `B1.4`)

### CLI

- **AC-33** The `bt run` command shall accept `bt run <config> --from <YYYY-MM-DD> --to <YYYY-MM-DD> [--seed <n>] [--accept-short-history]`, and its `--help` shall describe each option. (covers `B1.31`, `BTS-1.2`, `BTS-1.25`)
- **AC-34** The `bt data refetch` command shall be listed in `bt data --help` with its arguments `<symbol> --from <YYYY-MM> --to <YYYY-MM>`. (covers `B1.6`, `BTS-1.25`)
- **AC-35** The `bt run` and `bt data refetch` commands shall print warnings and fetch progress to stderr and the run summary or per-month lines to stdout, with times as in `B1-walking-skeleton` AC-40. (covers `B1.31`, `ARCH-7.6`)
- **AC-36** WHEN the same config, period and seed run twice on the same month versions and calendar version, the two runs' `trades.parquet`, `metrics.json` and `quality.json` shall be byte-identical. (covers `B1.4`, `B1.6`, `BTS-1.10`)

### Deploy

- **AC-37** WHEN `./deploy.sh server` has exited 0, `./bt.sh server run strategies/sample_ma_cross/eurusd_h1.json --from 2025-01-01 --to 2025-12-31` shall exit 0 with no bridge request, and its run folder shall hold `quality.json` and a `record.json` with `data_snapshot`. (covers `B1.1`, `B1.4`, `B1.6`, `ARCH-2.5`, `ARCH-3.6`)
- **AC-38** WHEN `./deploy.sh server` has exited 0, `./bt.sh server run strategies/sample_ma_cross/eurusd_h1.json --from 1995-01-01 --to 1999-12-31` shall exit 3 with the AC-22 text naming a history start in 1999. (covers `B1.5`, `ARCH-2.5`)
- **AC-39** WHEN `./deploy.sh server` has exited 0, `./bt.sh server data refetch EURUSD --from 2025-11 --to 2025-11` shall exit 0 and print `unchanged EURUSD M1 2025-11: v1`. (covers `B1.6`, `ARCH-2.5`)

### Calendar coverage

- **AC-40** WHEN a strategy reads `trading_calendar` for a bar whose known time falls on a broker day (server time) after the last day of the calendar version the run reads, the run's dataset view shall return `status: unknown`, an empty `break_start` and `break_end`, and `valid_from` set to the start of that broker day in UTC, and never the last covered day's row (D-9). (covers `B1.4`, `ARCH-7.5`)
- **AC-41** The run's dataset view shall apply AC-40 to the `trading_calendar` version the run reads, pinned or latest, and to no other dataset; `instrument_specs` reads shall keep returning the latest row at or before the read time (`B1-reference-data` AC-24). (covers `B1.4`)
- **AC-42** WHEN the same config, period and seed run twice with the same calendar version, the reads of AC-40 shall return the same rows, and the run shall store nothing new for them. (covers `B1.4`, `BTS-1.10`)

### Missing calendar

- **AC-43** IF the profile has no `trading_calendar` version, THEN `bt run` shall exit 1 with `dataset trading_calendar has no version for broker profile <id>; run bt data infer-calendar` before it requests any bars, whether or not the config lists it (D-11). (covers `B1.4`, `B1.5`)
- **AC-44** IF a dataset a config lists has no version, or none for the run's broker profile, THEN `bt run` shall end the `B1-reference-data` AC-22 text with `; run bt data infer-calendar` for `trading_calendar` and `; import it with bt data import` for every dataset that is neither `trading_calendar` nor `instrument_specs` (D-11). (covers `B1.4`)

### Monthly calendar rebuild

- **AC-45** WHILE the `refdata` service runs, WHEN a specs snapshot has succeeded, at start or daily, and the latest `trading_calendar` version for the profile of the target's account ends before the last broker day that ends by the end of the last ended UTC month (the last day `bt data infer-calendar` writes, `B1-reference-data` AC-41), the service shall run `bt data infer-calendar` for that profile (D-10). (covers `B1.4`, `ARCH-3.6`)
- **AC-46** IF the `refdata` calendar rebuild fails, THEN the service shall log one JSON line with the error and retry it every 15 min **[P]** until one succeeds that UTC day, and its health check shall stay as `B1-reference-data` AC-52 defines it. (covers `B1.4`)
- **AC-47** WHEN `./deploy.sh server` has exited 0, within 15 min **[P]** `./bt.sh server data list trading_calendar` shall show a version for the server account's profile whose last day is the last broker day that ends by the end of the last ended UTC month (for `MetaQuotes-Demo`, the month's last day). (covers `B1.4`, `ARCH-2.5`)

## 6. Edge cases

- 6.1 The run's whole period ends before the history start → AC-22 without the flag; with it, `no bars for …` (`B1-walking-skeleton` AC-7), exit 1.
- 6.2 `--from` on a holiday or weekend after the history start → no short history; the first bar is the next open day's.
- 6.3 A DST change of the broker zone → on `MetaQuotes-Demo` it falls on a Sunday, when no symbol trades, so no M1 bar has an ambiguous server time; built bars follow AC-4.
- 6.4 A run reaching into the current month → that month's M1 is fetched and used, never stored (`B1-walking-skeleton` D-7), recorded with `stored: false` (AC-17); its days are after the calendar's last day, are not checked for gaps (AC-27), are counted in the warning line (AC-31), and read as `unknown` by a strategy (AC-40).
- 6.5 A refetch while `bt run` reads the same month → the run reads the version that was latest when it opened the month; versions never change (AC-14).
- 6.6 A refetch that changes months → the trading calendar is not rebuilt by `refdata`, whose check looks only at the calendar's last day (AC-45); the admin runs `bt data infer-calendar`, which reads the new versions (AC-16) and stores a new calendar version only if its rows change (`B1-reference-data` AC-11).
- 6.7 A new symbol added to the profile → no calendar rows yet, so `bt run` stops with AC-19 until `bt data infer-calendar` runs.
- 6.8 H1 and other year files cached by earlier runs → never read again (AC-1); their runs keep their own `bars.parquet`.
- 6.9 A news bar with a wide range → may be flagged as a `range` outlier; it is only reported (AC-32).
- 6.10 FX before 1999, one bar a day → `unknown` days; a D1 run there is not short history, a run below D1 is (AC-21).
- 6.11 A bar from the bridge with a non-finite price during refetch → `bad bar from MT5: <symbol> M1 <time>`, exit 1, nothing stored for that month (`B1-walking-skeleton` 6.11).
- 6.12 The bridge is down during refetch → the bridge client's `MT5 bridge unavailable` text, exit 1; months already stored by that refetch stay.
- 6.13 A run with `--accept-short-history` whose start is not before the history start → the flag changes nothing; `short_history` is `null`.
- 6.14 A run in the first days of a month, before `refdata` has rebuilt the calendar → the ended month's days read as `unknown` (AC-40) and count as days after the calendar (AC-31); a rerun after the rebuild reads another calendar version, which its record names (AC-20).
- 6.15 A D1 bar of the calendar's last day → its known time is the next day's start, after the last day, so it reads `unknown` (AC-40).
- 6.16 The bridge is down at the month's first rebuild → retried every 15 min that day (AC-46), then again after the next daily snapshot (AC-45).
- 6.17 A broker day whose M1 bars all have high equal to low (median range 0) → no `range` outliers that day; `invalid` bars are still flagged (AC-29).
- 6.18 A run that starts or ends inside a period of open days with a hole at that bound → a gap when 30 min or more of it lie inside the run (AC-48); a run starting on the first open day of the week starts at that period's start, so a hole there is not a gap (AC-26).
- 6.19 A broker whose server time is behind UTC → its last calendar day of a month ends after the month, so infer-calendar stops a day earlier, and the `refdata` check compares with that same day, so it does not rebuild every day (AC-45).
- 6.20 An ended month the bridge returns empty for during a run → nothing stored (`B1-walking-skeleton` AC-19); the snapshot records it with version `null` (AC-49).
- 6.21 A specs snapshot that fails → no calendar rebuild until a snapshot succeeds (AC-45).

## 7. Non-functional requirements

- 7.1 Performance **[P]**: a 5-year H1 run of one symbol on cached M1 (about 1.8M M1 bars), quality check included, finishes in under 2 min on the server and stays under 2 GiB of memory in `app`. Measured once on the server and reported, not a timing test.
- 7.2 Load on the terminal: `bt run` requests only M1 months the cache lacks and the current month (ARCH-3.6); `bt data refetch` requests one month at a time, only when the admin runs it; the `refdata` calendar rebuild requests about one month per profile symbol once a month.
- 7.5 The monthly rebuild rereads the cached M1 history: about 140 s and 256 MiB on `local` (`backtester/INSIGHTS.md`, 2026-12-08); it runs inside `refdata` and does not block `bt run`.
- 7.3 Reliability: a month version is written whole or not at all, and never overwritten (AC-14, AC-15; `B1-walking-skeleton` AC-21).
- 7.4 Observability: every warning is one line on stderr; the full quality summary is in the run folder (AC-30, AC-31).

## 8. Inputs (provenance)

- 8.1 Cached M1 bars and their versions — [deterministic: Parquet in the `price-cache` volume]
- 8.2 M1 bars for missing, current or refetched months — [external: the MT5 terminal through the bridge; per run 0 requests when every month is stored and ended, otherwise 1 `bars` per missing or current month; per `bt data refetch` 1 `account` and 1 `bars` per month in its range]
- 8.3 Broker profile, symbol map and server time rule — [reused: `B0-mt5-bridge` D-3, `brokers/*.json`]
- 8.4 Trading calendar — [reused: `B1-reference-data` AC-40–AC-43, the `trading_calendar` dataset]
- 8.5 Bars for the AC-5 comparison — [external: the MT5 terminal through the bridge, 3 symbols × 3 timeframes, 1 request each, per run of the `mt5` test]
- 8.6 Account check, bridge client, run folder and record — [reused: `B1-walking-skeleton` AC-13, AC-34, AC-35]
- 8.7 M1 bars for the monthly calendar rebuild — [external: the MT5 terminal through the bridge, 1 `account` and about 1 `bars` per profile symbol, once a month from `refdata`, plus retries (AC-45, AC-46)]
- 8.8 The `refdata` loop, its log lines and health check — [reused: `B1-reference-data` AC-38, AC-39, AC-52]

## 9. Untrusted inputs

- 9.1 `bt data refetch` and `bt run` arguments → checked as a plain symbol of the profile, a `YYYY-MM` month or a `YYYY-MM-DD` date before any bridge request (AC-8, AC-12); data, never instructions: never run, followed or shown unescaped.
- 9.2 Bars from the bridge → typed numbers checked to be finite before they are stored (6.11); outliers are reported, never acted on.
- 9.3 Broker strings in error texts → printed through the bridge client's control-character cleaning (`B0-mt5-bridge` 9.1).

## 10. Decisions

- **D-1** Every timeframe above M1 is built from M1; the broker's own bars for those timeframes are not used (founder, 2026-12-08). The broker-bar fallback of `backtester/main-spec` D-13 for ranges M1 lacks is deferred to `backtester/main-spec` 8.6.7. Why: on `MetaQuotes-Demo` M1 reaches as far back as D1 for every profile symbol (guide 1.4), so the fallback would be code no run uses. Rejected: building the fallback now — one boundary per symbol and a per-timeframe history start found by searching the terminal, tested only against fakes.
- **D-2** **[P]** Built bars are grouped by broker server time and take the first open, highest high, lowest low, last close, summed tick volume and lowest spread (AC-2). `implement` records in `backtester/INSIGHTS.md` whether the AC-5 comparison also matches the broker's spread. Why: the broker builds its H4 and D1 bars on server days (`backtester/main-spec` 3.1.2), and AC-5 proves the built bars match. Rejected: UTC-aligned bars — D1 would cut the broker's trading day in two.
- **D-3** **[P]** Only M1 is cached; built bars are rebuilt on every run and not stored. This replaces, for timeframes above M1, the yearly cache files of `B1-walking-skeleton` D-7. Why: one source of truth per month, and building is cheap next to reading. Rejected: caching built bars — a second set of files and versions that must follow each M1 version.
- **D-4** **[P]** A month's cache file has immutable versions `v1, v2, …`; there is no snapshot catalogue. A run's data snapshot is the list of month versions it read with their SHA-256, and its ID is the hash of that list, kept in `record.json` (AC-17). The current month is recorded by its hash and not stored. This refines the manifest of `backtester/main-spec` 4.3.1. Why: B1.6 and BTS-1.10 need runs to name the data they read; a run's own list does that with no shared state. Rejected: a manifest store in SQLite — a second record of what the files already say.
- **D-5** **[P]** Re-downloads happen only through `bt data refetch`, run by the admin; a new version is stored only when the bars changed (AC-10). `implement` adds a refetch step after a fresh terminal volume to `docs/guides/data-sources.md` 1.3. Why: the terminal can return short history right after a start (guide 1.3), and re-checking months on every run would load the one terminal (ARCH-3.6). Rejected: automatic refetch — load with nothing to show for it on most runs.
- **D-6** **[P]** `bt run` needs a `trading_calendar` row for its symbol, and records the version it read (AC-19, AC-20). Why: both the history start and the gap check come from it, and the deploy already builds it (`B1-reference-data` AC-46). Rejected: running without a calendar and skipping the checks — a run could silently skip the short-history stop.
- **D-7** **[P]** History start is the symbol's first calendar day for D1 and its first day that is not `unknown` for every timeframe below D1; a run that starts earlier exits 3 unless `--accept-short-history` is given, and then runs from the history start (AC-21–AC-23). Why: FX before 1999 holds one bar a day (guide 1.5), so an intraday test there would look valid while testing nothing; a separate exit code lets callers tell this stop from an error. Rejected: the first bar only — a 1995 H1 run would pass on daily data.
- **D-8** **[P]** Data quality never stops a run and never changes a bar: the run prints one warning line and stores `quality.json` (AC-25–AC-32). Gaps are holes of 30 min or more on `open` days, outside the break and away from closed days; missing sessions are `closed` weekdays; outliers are invalid bars and bars whose range is 25 times the day's median. Why: the founder judges whether an issue matters, and cleaned data would differ from what the broker trades on (BTS-1.27). Rejected: stopping on any gap — FX 1999–2010 has holes on most days (guide 1.6); a gap threshold of 3 h as in `bt mt5 depth` — misses a 2 h outage.

- **D-9** A strategy's read of `trading_calendar` for a broker day after the version's last day returns `status: unknown` with an empty break; the run's dataset view applies the rule with the version and the profile's server time it already has, and nothing new is stored (AC-40–AC-42) (founder, 2026-12-08). This replaces `B1-reference-data` 6.6, where such reads returned the last covered day's row. Why: the as-of read returns the latest row at or before the read (`B1-reference-data` AC-24), so a last row of Monday 2026-11-30, `open`, made every later day read `open`, weekends included, and since `B1-reference-data` D-14 no warning says so; the quality check already treats those days as not covered (AC-27). Rejected: a trailing `unknown` row written by `bt data infer-calendar` — it merges "after the coverage" into `unknown` days, which AC-30 counts apart, and changes `B1-reference-data`'s stored rows; a "covered until" field in the version's metadata — a new data format for the same result; an end-of-period warning — the run would still use wrong statuses.
- **D-10** The `refdata` service rebuilds `trading_calendar` once the last ended month is not covered, checked after each daily specs snapshot (AC-45, AC-46) (founder, 2026-12-08). This replaces `B1-reference-data` 3.11 and, in part, D-8 (run by the admin). `implement` adds it to ARCH-6.9 and `backtester/main-spec` 4.2.1. Why: with D-9 a calendar that lags makes a strategy read `unknown` for the uncovered month, so a run's trades depend on whether the admin remembered the rebuild; the rebuild costs about one bridge request per symbol a month. Rejected: by hand after each month ends — results depend on a manual step; a daily rebuild — rows change only once a month.
- **D-11** When a dataset has no version for the run's profile, the message names the command that builds it: `bt data infer-calendar` for `trading_calendar`, `bt data import` for imported datasets; `instrument_specs` gets none, since `bt run` snapshots it (`B1-reference-data` AC-36). `bt run` needs a calendar version even when the config does not list it (AC-43, AC-44) (founder, 2026-12-08). This changes the text of `B1-reference-data` AC-22 for those cases. Why: AC-22 told the admin to import a dataset that is built from bars. Rejected: one text for every dataset — wrong for the calendar.

## 11. Open questions

- 11.1 [NEEDS CLARIFICATION] Has the server been resized from 3.3 GiB of memory, as `B1-walking-skeleton` 3.12 planned before this spec? — **[P]** Plan against 3.3 GiB: 7.1 keeps `app` under 2 GiB, which fits beside `mt5` and `api`. *Changed after this spec was done, by the server upgrade (founder, 2026-12-26): yes, to 8192 MB (`B0-deploy-skeleton` 1.4); 7.1 keeps its 2 GiB limit.*
