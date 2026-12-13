# B2: Data view: price coverage, gaps and reference datasets

- Status: done
- Stage: `B2.9` — Done when: "every run opens on the server from its link, on desktop and phone, with its chart, toggleable chart elements, tables and stats, in English and Russian; the data view shows coverage and gaps."
- Supersedes: —
- Changed later: fixes-2026-12-13 (2026-12-13, after this spec was done): AC-16, AC-19, AC-21, AC-32, 7.3

## 1. Problem and motivation

- 1.1 The admin (the founder) can't see which price data the server holds: which symbols and months are cached, from when history starts, and where it has gaps or bad bars. Today that shows only per run, in `quality.json` and a stderr line (`B1-market-data` AC-25–AC-31), so a gap is found only after a backtest over it (BTS-1.41).
- 1.2 The reference datasets (margins, instrument specs, trading calendar) and their versions are visible only through the CLI and the files of the `datasets` volume (BTS-1.42).
- 1.3 `api` mounts neither the `price-cache` nor the `datasets` volume (`compose.yaml`, found 2026-12-12), and the top bar has only Runs.

## 2. Goals

- 2.1 A Data page with one row per symbol of a broker profile: cached range, months, history start, gaps, longest gap, closed weekdays, outlier bars and calendar version (B2.9, BTS-1.41).
- 2.2 Per symbol, a month grid and its gaps, outlier bars and closed weekdays (BTS-1.41).
- 2.3 The reference datasets with their latest version, and each dataset's versions (BTS-1.42).
- 2.4 View only, with no MT5 request: every number comes from the cache files and dataset versions (BTS-1.42).

## 3. Non-goals

- 3.1 Imports, refetches or calendar rebuilds from the page — they stay in the CLI (`bt data import`, `bt data snapshot-specs`, `bt data infer-calendar`, `bt data refetch`); BTS-1.42 keeps the UI view only.
- 3.2 Timeframes other than M1 as their own rows — only M1 is cached and every timeframe is built from it (`B1-market-data` D-1, D-3), so one symbol row covers all its timeframes (AC-17).
- 3.3 The months a broker offers beyond what is cached and the calendar says: the page never asks MT5 (AC-11).
- 3.4 The Data page on phones — desktop-first (BTS-1.43, `DESIGN.md` Known Gaps); it renders from 360 px wide without sideways page scroll.
- 3.5 Later: clicking a month to list only its gaps; which configs use a dataset (`DESIGN.md` Known Gaps); a dataset's rows.

## 4. User stories

- 4.1 As the admin, before a 10-year EURUSD backtest, I open Data, see EURUSD cached from 2015-01 with 12 gaps, the longest 2 h 05 m on 2022-03-08, open Details and see which months hold them.
- 4.2 As the admin, I check that `cme_margins` v4 is the latest and reaches 2026-12-01 before I run `margin_zone_e50`.

## 5. Acceptance criteria

### API: price data

- **AC-1** WHEN `GET /api/v1/data/prices` is called with an optional `profile`, the API shall answer 200 with `{"profiles": [...], "profile": <id or null>, "profile_file": true|false, "calendar": {"version": <n>, "last_day": "YYYY-MM-DD"} or null, "symbols": [...]}`: `profiles` the broker profiles with a `brokers/<id>.json` file or a folder in the price cache, sorted; `profile` the one given, or else the first of `profiles`; `profile_file` true when that profile has a `brokers/<id>.json` file, else false (false too when `profile` is null); `calendar` that profile's latest `trading_calendar` version. (covers `B2.9`, `BTS-1.41`)
- **AC-2** WHEN `GET /api/v1/data/prices` answers for a profile, `symbols` shall hold one entry per symbol in the profile's symbol map or in its cache folder, sorted by symbol, each with `symbol`, `cached_from` and `cached_to` (`YYYY-MM`, null when none is cached), `months` (cached months), `history_from` (the history start of `B1-market-data` D-7 for timeframes below D1, or null), `gaps`, `longest_gap` (`start`, `end`, `minutes`, or null), `closed_weekdays` and `outliers` (counts). (covers `B2.9`, `BTS-1.41`)
- **AC-3** The data view shall find a symbol's gaps, closed weekdays and outlier bars as the quality check of `B1-market-data` AC-26–AC-29 finds them, run over the M1 bars of the latest version of every cached month, once per run of consecutive cached months, from its first month's start to its last month's end, against the profile's latest `trading_calendar` version (D-1, D-3). (covers `B2.9`, `BTS-1.41`)
- **AC-4** WHEN `GET /api/v1/data/prices/{profile}/{symbol}` names a profile and symbol of AC-1 and AC-2, the API shall answer 200 with `months`: one entry per month from January of the year of the earlier of `history_from` and `cached_from`, or of the current UTC year when both are null, to the current UTC month, each with `month` (`YYYY-MM`), `status` (`cached`, `not_cached`, `current` or `before_history`), `version` (the latest cached version, or null) and `gaps` (gaps that start in that month), and `closed_weekdays`, the list of broker dates. (covers `B2.9`, `BTS-1.41`)
- **AC-5** The month status shall be `current` for the current UTC month, `before_history` for a month that ends before `history_from`, `cached` for a month with a cache file, and `not_cached` for every other month. (covers `B2.9`, `BTS-1.41`)
- **AC-6** WHEN `GET /api/v1/data/prices/{profile}/{symbol}/gaps` is called with `limit` (1–500, default 10) and `offset` (default 0), the API shall answer 200 with `{"gaps": [...], "total": <n>}`: the symbol's gaps, longest first and the earlier of equal ones first, each with `start`, `end` (UTC) and `minutes`. (covers `B2.9`, `BTS-1.41`)
- **AC-7** WHEN `GET /api/v1/data/prices/{profile}/{symbol}/outliers` is called with `limit` (1–500, default 10) and `offset` (default 0), the API shall answer 200 with `{"outliers": [...], "total": <n>}`: the symbol's outlier bars in time order, each with `time` (UTC) and `reason` (`invalid` or `range`). (covers `B2.9`, `BTS-1.41`)
- **AC-8** IF the profile has no `trading_calendar` version or no `brokers/<id>.json` file, THEN the price-data endpoints shall answer `calendar` null, `history_from`, `gaps`, `longest_gap`, `closed_weekdays` and `outliers` null, every month either `cached`, `not_cached` or `current`, and empty gap and outlier lists. (covers `B2.9`, `BTS-1.41`)

### API: reference datasets

- **AC-9** WHEN `GET /api/v1/data/datasets` is called, the API shall answer 200 with `{"datasets": [...]}`: one entry per dataset name and scope in the `datasets` volume, sorted by name then scope, each with `name`, `kind`, `scope`, `description`, and of its latest version `latest` (the number), `rows`, `first_utc`, `last_utc`, `imported_utc` and `source`. (covers `B2.9`, `BTS-1.42`)
- **AC-10** WHEN `GET /api/v1/data/datasets/{name}/{scope}` names a stored dataset, the API shall answer 200 with `{"versions": [...]}`: every version, newest first, each with `version`, `rows`, `first_utc`, `last_utc`, `imported_utc`, `source` and `rows_sha256`. (covers `B2.9`, `BTS-1.42`)

### API: limits

- **AC-11** The data endpoints shall read only the price cache, the dataset versions and the broker profiles, and shall send no request to the MT5 bridge. (covers `B2.9`, `BTS-1.42`)
- **AC-12** IF a profile, symbol or dataset in the path does not match the cache's or dataset store's name pattern or names nothing stored, THEN the API shall answer 404 and read no file outside the volume. (covers `B2.9`)
- **AC-13** IF `limit` or `offset` is outside the values of AC-6 and AC-7, THEN the API shall answer 422. (covers `B2.9`)
- **AC-14** The `api` service shall mount the `price-cache` and `datasets` volumes read-only, and no data endpoint shall write a file. (covers `B2.9`, `ARCH-6.6`)

### Data page

- **AC-15** The top bar shall show Data after Runs, opening `/data`. (covers `B2.9`)
- **AC-16** WHEN `/data` opens, the Data page shall show the title Data, `Broker profile <id> · view only · times in <zone>`, a profile select when `profiles` holds more than one, and the Price data table with columns Symbol, Cached from, Cached to, Months, History from, Gaps (`⚠ <n>` when not 0), Longest gap, Closed weekdays, Outlier bars, Calendar (`v<n>`) and a Details button. (covers `B2.9`, `BTS-1.41`) *Changed after this spec was done, by fixes-2026-12-13 AC-16 and AC-18, 2026-12-13: the Price data table has no Details button and no column for it.*
- **AC-17** The Price data section shall say `Only M1 is cached; every timeframe is built from it, so one row covers all timeframes of an instrument. Weekends, holidays and daily breaks are not gaps.` and, under the table, `Gaps: 30 min or more with no M1 bar on a day the calendar marks open, outside its daily break. Closed weekdays are holidays, counted apart and never gaps. Checked against trading_calendar v<n>, which covers to <last day>.` (covers `B2.9`, `BTS-1.41`)
- **AC-18** IF a symbol has no cached month, THEN its row shall show `not cached` in Cached from, `0` months and `—` in the gap, closed-weekday and outlier columns. (covers `B2.9`, `BTS-1.41`)
- **AC-19** WHEN the admin presses a symbol's Details, the Data page shall show that symbol's panel: `<symbol> · M1 by month`, `<n> months cached · <first day> to <last day> · <current month> is fetched per run`, the month grid, its gaps 10 a page, its outlier bars 10 a page with `kept as the broker sent them`, and `<n> closed weekdays from <first month> to <last month>, e.g. <the last two dates>. Not gaps.`; the first symbol with a cached month is shown when the page opens. (covers `B2.9`, `BTS-1.41`) *Changed after this spec was done, by fixes-2026-12-13 AC-16, 2026-12-13: the panel opens on a click, Enter or Space on the symbol's row, not on a Details button.*
- **AC-20** The month grid shall show one row per year and one 28×20 px cell per month: `cached` with a `surface-2` fill and border, `cached` with gaps in `warning-bg` with the gap count, `not_cached` with a dashed border, `current` with a dashed ink border and `·`, `before_history` blank, with a legend naming each under the grid (`DESIGN.md` Components). (covers `B2.9`, `BTS-1.41`)
- **AC-21** The Data page shall show the Reference datasets table with columns Dataset, Kind, Scope, Latest, Rows, From, To, Imported, Source and a Versions button. (covers `B2.9`, `BTS-1.42`) *Changed after this spec was done, by fixes-2026-12-13 AC-17 and AC-18, 2026-12-13: the table has no Versions button and no column for it.*
- **AC-32** WHEN the admin presses a dataset's Versions, the Data page shall show `<name> · versions, newest first`, the dataset's description and its versions with Version (`v<n> · latest` for the newest), Rows, From, To, Imported, Source and Rows SHA-256 shortened to `<first 8>…<last 4>`. (covers `B2.9`, `BTS-1.42`) *Changed after this spec was done, by fixes-2026-12-13 AC-17, 2026-12-13: the versions open on a click, Enter or Space on the dataset's row, not on a Versions button.*
- **AC-22** The Data page shall end with `View only. Data changes from the CLI: bt data import, bt data snapshot-specs, bt data infer-calendar and bt data refetch.` and show no control that changes data. (covers `B2.9`, `BTS-1.42`)
- **AC-23** The Data page shall show months as `YYYY-MM`, days as `YYYY-MM-DD`, times in the browser's zone as `YYYY-MM-DD HH:MM`, lengths as `2 h 05 m` or `48 m`, and counts with thousands separators. (covers `B2.9`)

### States

- **AC-24** IF the AC-1 answer has `profile_file` true and `calendar` null, THEN the Data page shall show a warning strip `No trading calendar for <profile>: gaps can't be checked. Run bt data infer-calendar.` and the table of AC-18's dashes for every symbol. (covers `B2.9`, `BTS-1.41`)
- **AC-33** IF the AC-1 answer has `profile_file` false and `profile` not null, THEN the Data page shall show the warning strip `No broker profile file for <profile>: gaps can't be checked.` in place of AC-24's, and the table of AC-18's dashes for every symbol. (covers `B2.9`, `BTS-1.41`)
- **AC-25** IF no profile is found, THEN the Data page shall show `No price data yet` and `bt run fetches the months a run needs; bt data refetch fetches more.` (covers `B2.9`)
- **AC-26** IF no dataset is stored, THEN the Reference datasets section shall show `No reference datasets yet` and `Import one with bt data import.` (covers `B2.9`, `BTS-1.42`)
- **AC-27** IF a data request fails, THEN its section shall show an error strip with the reason, the HTTP status and Retry, and the other sections shall stay as they are. (covers `B2.9`)
- **AC-28** WHILE a section's request is pending, the Data page shall show skeletons in that section's shape. (covers `B2.9`)

### Access, languages, server

- **AC-29** The public proxy of `B2-run-viewer` D-2 shall pass `GET` and `HEAD` for `/api/v1/data` and `/api/v1/data/*` (D-2). (covers `B2.9`)
- **AC-30** The Data page shall show every label, header, note and empty text in English and Russian by the language switch (`B2-run-viewer` B2.12); CLI commands, names and versions stay as they are. (covers `B2.9`)
- **AC-31** WHEN `./deploy.sh server` has exited 0, `https://<PUBLIC_HOST>/data` shall show the server's profile with EURUSD and XAUUSD rows matching the server's cache, and the three reference datasets with their versions, in English and with `?lang=ru` in Russian. (covers `B2.9`, `BTS-1.41`, `BTS-1.42`)

## 6. Edge cases

- 6.1 A month with several versions → only the latest counts, and the grid shows its number on hover (`v3`).
- 6.2 A gap that crosses a month boundary between two cached months → one gap (the check runs over each run of consecutive cached months, AC-3), counted in the month it starts.
- 6.3 A `not_cached` month between two cached months → the months on each side are checked apart, so nothing inside the uncached month is a gap; each side's end is a range bound, and a hole it cuts is a gap when 30 min or more of it lie inside the cached months (`B1-market-data` AC-48).
- 6.4 Days after the calendar's last day → not checked for gaps (`B1-market-data` AC-27); the note under the table names the calendar's last day.
- 6.5 A symbol in the cache but not in the profile's symbol map → it still has a row (AC-2).
- 6.6 A profile folder in the cache with no `brokers/<id>.json` → listed; its symbol map is empty, so only cached symbols show; with no server time rule there are no broker days, so it reads as AC-8, AC-1 answers `profile_file` false, and the page shows the strip of AC-33, not AC-24's.
- 6.7 FX history with holes on most days (`docs/guides/data-sources.md` 1.6) → thousands of gaps; the counts stay exact and the lists page.
- 6.8 A refetch or a run writes a new month version while the page is open → a reload shows it; the open page keeps what it read.
- 6.9 A dataset name used in two scopes (`global` and a profile) → two rows.

## 7. Non-functional requirements

- 7.1 Performance: on the server, `GET /api/v1/data/prices` answers within 60 s for 4 symbols of 144 cached months each the first time after an `api` start or a month change, and within 0.5 s while no month version or calendar version has changed, within the `api` service's 300 MiB memory budget (`B2-run-viewer`) (founder, 2026-12-12). `api` starts the check of every profile's symbols in the background when it starts, and a change rechecks only the symbol whose month versions changed (D-1). Measured 2026-12-12 on `local`: the check fed `Bar` objects costs about 3.5 µs a bar (about 60 s for 18 M bars), reading the month files as Arrow columns about 0.2 µs a bar; the local cache holds 23 M M1 bars, EURUSD from 1971 (671 months).
- 7.2 Load: no MT5 request (AC-11).
- 7.3 Accessibility: grid cells carry their status and gap count as text (title and screen-reader label), never colour alone; Details and Versions work from the keyboard. *Changed after this spec was done, by fixes-2026-12-13 AC-16 and AC-17, 2026-12-13: rows that open a panel take the keyboard focus and work from Enter and Space (`aria-current` marks the open one); there are no Details or Versions buttons.*

## 8. Inputs (provenance)

- 8.1 Cached M1 months and their versions — [deterministic: the `price-cache` volume, `B1-market-data`]
- 8.2 Gaps, closed weekdays, outliers — [reused: `B1-market-data` quality check, AC-26–AC-29]
- 8.3 Trading calendar and history start — [reused: `B1-reference-data` `trading_calendar` versions, `B1-market-data` D-7]
- 8.4 Broker profiles and symbol maps — [reused: `brokers/<id>.json` in the image]
- 8.5 Reference datasets and versions — [deterministic: the `datasets` volume, `meta.json` of each version]

## 9. Untrusted inputs

- 9.1 Profile, symbol and dataset names in the path — matched against the stores' name patterns before any file access (AC-12); never joined into a path otherwise.
- 9.2 Dataset descriptions and sources come from imports the admin ran — shown as text only (React escaping), never as HTML or links.

## 10. Decisions

- **D-1** **[P]** The data view checks a symbol's cached months with the run's quality check, one pass per run of consecutive cached months, and `api` keeps each symbol's result in memory, keyed by its months' latest versions and the calendar version, until one of them changes; it computes them in the background when it starts (founder, 2026-12-12). Why: the same rules as a run's `quality.json`, so a number on the Data page and in a run agree; one pass finds gaps across month ends; a check of the whole cache takes tens of seconds (7.1), so the first visit after a deploy should not pay it. Rejected: storing a per-month quality file when a month is cached — a second writer path, and months cached before it would have none; checking each month alone — misses gaps across month ends; one pass over the whole range, uncached months included — an uncached month would read as one long gap.
- **D-2** **[P]** The Data page is public read-only, like run links: the proxy allowlist of `B2-run-viewer` D-2 gains `/api/v1/data` and `/api/v1/data/*`. Why: it holds symbols, months and dataset versions, nothing secret, and the founder reads it on the public host too. Rejected: Data behind the tunnel only — the top bar link would fail on the public host.

- **D-3** The quality check of `B1-market-data` gains a column input: a month's times and prices as Arrow columns. Only holes of 30 min or more between bars go through the calendar logic, and each broker day's median range comes from the columns; its result equals that of the check fed `Bar` objects for the same bars, and `bt run` uses the same input (founder, 2026-12-12). Why: fed `Bar` objects the check takes about 3.5 µs a bar, so 18 M bars take about 60 s (7.1); a shorter hole can never be a gap (`B1-market-data` AC-26). Rejected: a second gap check for the data view — two sets of rules that could drift apart; the `Bar` path as it is — misses 7.1.

## 11. Open questions

_None._
