# B2: Run panels: key stats, tables, run log, Run details, phone layout, deleting a run

- Status: done
- Stage: `B2.5`, `B2.8`, `B2.10`, `B2.13`, `B2.14` — Done when: "every run opens on the server from its link, on desktop and phone, with its chart, toggleable chart elements, tables and stats, in English and Russian; the data view shows coverage and gaps."
- Supersedes: `B2-run-viewer` D-4, for deleting a run only (D-5)
- Changed later: B6-chart-jumps (2026-12-12, after this spec was done): AC-27, 6.11
- Changed later: B6-table-navigation (2026-12-12, after this spec was done): AC-4, AC-5, AC-26, AC-36, D-3
- Changed later: fixes-2026-12-13 (2026-12-13, after this spec was done): AC-18
- Changed later: run-origin-2026-12-13 (2026-12-13, after this spec was done): AC-18, D-5
- Changed later: B6-open-access (2026-12-14, after this spec was done): AC-42, AC-47
- Changed later: B3-live-runner (2026-12-14, after this spec was done): AC-39
- Changed later: B3-live-view (2026-12-14, after this spec was done): AC-6, AC-17, AC-24
- Changed later: B3-drift-check (2026-12-15, after this spec was done): AC-20
- Changed later: B1-independent-positions (2026-12-17, after this spec was done): AC-17, AC-21, AC-22
- Changed later: B5-trade-breakdown (2026-12-22, after this spec was done): AC-20

## 1. Problem and motivation

- 1.1 The run viewer (`B2-run-viewer`) shows the header and the chart only. The admin (the founder) and traders who open a run link from chat can't see how the run did (net P&L, win rate, drawdown), nor what it did trade by trade, order by order and signal by signal (BTS-1.8, BTS-1.35, BTS-1.36).
- 1.2 What a run met on its way (data gaps, outlier bars, late reference data, ambiguous same-bar fills, short history) goes only to `bt run`'s stderr or into `quality.json`. Nothing keeps it per run as a list, and the viewer shows none of it (BTS-1.46).
- 1.3 The versions a run ran on (B1.27) are in `record.json`, but the API passes only part of the record, and only 9 of the metrics in `metrics.json`, through `MetricsOut`, and none of `quality.json` (found 2026-12-12).
- 1.4 On a phone, the viewer renders but has no designed layout: no stats, no tables, and the legend takes the page (BTS-1.43).
- 1.5 A run can't be removed: a test run or a mistaken one stays in the Runs list and in the tier counts for good (BTS-1.47, founder, 2026-12-12).

## 2. Goals

- 2.1 A warning strip and a key-stats row above the chart; a Run details tab with the run record, costs and data quality (B2.5).
- 2.2 Trades, Orders and Signals tabs, paged on the server, where a row click moves the chart to its time (B2.8).
- 2.3 A run log written by `bt run` and shown in a Log tab, filterable by a minimum level (B2.13, D-1, D-4).
- 2.4 The designed phone layout of the run viewer (B2.10).
- 2.5 Deleting a run from the run viewer behind a confirmation, only through the SSH tunnel and never through MCP (B2.14, D-5).

## 3. Non-goals

- 3.1 `B2.9`, `BTS-1.41`, `BTS-1.42` — the Data page is `B2-data-view`.
- 3.2 `B3.6`, `B3.7` — a live run's order, terminal and restart events in the log, live log ordering (newest first) and rows that appear on their own belong to B3 (`B3-live-events`, `B3-live-view`).
- 3.3 Strategies writing their own log rows (a `ctx.log` call): no strategy needs it yet. Later.
- 3.4 Backfilling a log for runs stored before this spec: run folders are never rewritten (`main-spec` 2.4); their Log tab says so (AC-20).
- 3.5 Translating log messages: they are English API text (D-2); only levels, sources and the interface around them are translated.
- 3.6 Later: sorting or filtering table columns; the open tab, page or log level in the URL (`?tab=`); `bt runs delete` on the CLI; deleting several runs at once or from a Runs list row; a "deleted" note on the Runs page; highlighting a selected trade's span on the chart.
- 3.7 Rerun, Save as config… and Stop… in the title row — B4.16, B4.17 and B3.

## 4. User stories

- 4.1 As a trader, I open a run link from chat on my phone, read Net P&L and the stats grid, open Trades, tap trade #17 and see it on the chart.
- 4.2 As the admin, I see `⚠ 3 data gaps · 2 warnings` above a run's stats, press Log ›, choose Warning and read each gap and the ambiguous trade #9; clicking a row shows it on the chart.
- 4.3 As the admin, on my desktop through the SSH tunnel, I delete a test run; it is gone from Runs and its strategy's tier count drops.

## 5. Acceptance criteria

### API

- **AC-1** WHEN `GET /api/v1/runs/{run_id}` names a stored run, the answer's `metrics` shall hold every key of the run's `metrics.json`, with its value unchanged. (covers `B2.5`, `B1.26`)
- **AC-2** WHEN `GET /api/v1/runs/{run_id}` names a run whose `record.json` holds `data_snapshot`, `datasets`, `fill_model`, `rerun_of` or `record_sha256`, the answer's `record` shall hold each of them, with its value unchanged. (covers `B2.5`, `B1.27`)
- **AC-3** WHEN `GET /api/v1/runs/{run_id}/trades` answers, each trade shall also hold `number` (its 1-based place in `trades.parquet`), `ambiguous` (false for runs stored without that column) and `r`: its points over the initial stop distance in points, rounded to 2 decimals, as `metrics.json`'s `avg_r` counts it, or null where the trade has no `initial_sl` or a zero distance. (covers `B2.8`, `BTS-1.35`)
- **AC-4** WHERE `GET /api/v1/runs/{run_id}/trades` or `GET /api/v1/runs/{run_id}/orders` is given `limit` (1–500) and `offset` (0 or more), the API shall answer only the rows from `offset` on, at most `limit` of them, in file order, plus `total`, the number of rows before paging; without `limit` it shall answer every row, as now, plus `total`. (covers `B2.8`, `BTS-1.35`) *Changed after this spec was done, by B6-table-navigation AC-3 (D-1), 2026-12-12: with `sort=desc` the rows come in reverse file order, `offset` counted from the last row.*
- **AC-5** WHEN `GET /api/v1/runs/{run_id}/signals` is called with `limit` (1–500, default 50) and `offset` (default 0), the API shall answer 200 with `{"signals": [...], "total": <n>}`: the rows of `signals.parquet` in file order from `offset`, at most `limit`, each with `number` (1-based), `time` (UTC, `YYYY-MM-DDTHH:MM:SSZ`), `name`, `price` and `text`; a run without `signals.parquet` gets an empty list and `total` 0. (covers `B2.8`, `BTS-1.35`) *Changed after this spec was done, by B6-table-navigation AC-3 (D-1), 2026-12-12: with `sort=desc` the rows come in reverse file order, `offset` counted from the last row.*
- **AC-6** WHEN `GET /api/v1/runs/{run_id}/log` is called with `level` (`info`, `warning` or `error`, default `info`), `limit` (1–500, default 50) and `offset` (default 0), the API shall answer 200 with `{"recorded": <bool>, "counts": {"info": <n>, "warning": <n>, "error": <n>}, "log": [...], "total": <n>}`: the rows of `log.parquet` at that level or above, in file order, paged as AC-4, each with `time` (UTC, `YYYY-MM-DDTHH:MM:SSZ`), `level`, `source`, `message`, `trade`, `order_id` and `signal`; `counts` per level over the whole log; `recorded` false, empty lists and zero counts for a run without `log.parquet`. (covers `B2.13`, `BTS-1.46`) *Changed after this spec was done, by B3-live-view AC-4 (D-5), 2026-12-14: the endpoint also takes `sort` (`asc`, the default, or `desc` for newest first), so the rows come in file order only with `asc`.*
- **AC-7** IF `limit`, `offset` or `level` is outside the values of AC-4–AC-6, THEN the API shall answer 422 and read no run file. (covers `B2.8`, `B2.13`)
- **AC-8** IF a run endpoint of AC-1–AC-6 names an ID that is not a run ID or no stored run, THEN it shall answer 404, as `B2-run-viewer` AC-5–AC-15 do. (covers `B2.8`, `B2.13`)

### Run log

- **AC-9** WHEN `bt run` or `bt rerun` stores a run, the run folder shall hold `log.parquet` with columns `time` (UTC), `level` (`info`, `warning`, `error`), `source` (`price_data`, `reference_data`, `costs`, `execution`, `run`), `message` (English text), `trade` (1-based trade number or null), `order_id` (or null) and `signal` (1-based signal number or null), sorted by `time`, then in the order the rows were made (D-1). (covers `B2.13`, `BTS-1.46`)
- **AC-10** WHEN the run's quality check (`B1-market-data` AC-25) finds gaps, the log shall hold one `warning` row from `price_data` per gap, at the gap's start, with `No <symbol> M1 bars for <length> on an open day.`, the length as `2 h 05 m` or `46 m`, hours counting on past a day (`26 h 05 m`). (covers `B2.13`, `BTS-1.46`)
- **AC-11** WHEN the quality check finds outlier bars, the log shall hold one `warning` row from `price_data` per outlier, at the bar's time, with `Outlier <symbol> M1 bar: invalid prices.` or `Outlier <symbol> M1 bar: range over 25 times the day's median.` (covers `B2.13`, `BTS-1.46`)
- **AC-12** WHEN the quality check lists missing sessions, the log shall hold one `info` row from `price_data` per closed weekday, at that broker day's start, with `No session: the trading calendar marks this weekday closed.` (covers `B2.13`, `BTS-1.46`)
- **AC-13** WHEN the run stores a trade flagged `ambiguous`, the log shall hold one `warning` row from `execution` at the trade's exit time, with `trade` set to its number and `Stop loss and take profit were both inside one M1 bar; the worse outcome counts.` (covers `B2.13`, `BTS-1.46`)
- **AC-14** WHEN `bt run` or `bt rerun` prints any other `warning: <text>` line to stderr for the run (late reference data, dataset or month versions missing or changed, short history accepted, bars with spread 0, the memory estimate, changed code versions), except the `data quality:` summary line, whose content AC-10–AC-12 and Run details show, the log shall hold one `warning` row with `<text>` as its message, at the period start, from `reference_data` for datasets, `price_data` for months and short history, `costs` for spreads and `run` for the rest. (covers `B2.13`, `BTS-1.46`)
- **AC-15** The run log shall not change any other run file, the run's result or `record_sha256`. (covers `B2.13`, `B1.27`)

### Warning strip, key stats, Run details

- **AC-16** WHILE a run's `quality.json` has gaps or its log has `warning` or `error` rows, the run viewer shall show a warning strip under the meta line: `⚠ <g> data gaps, longest <length> on <date>` when there are gaps (`<length>` as AC-10, `<date>` the longest gap's start day in the browser's zone as `YYYY-MM-DD`), then `· <w> warnings`, `<w>` the log's `warning` rows less its gap rows, and `· <e> errors` (each part only when not 0), and `Log ›` at the right, which opens the Log tab and scrolls it into view. (covers `B2.5`, `BTS-1.36`, `BTS-1.46`)
- **AC-17** The run viewer shall show the key stats from the run's metrics, in this order: Net P&L (USD, signed, `profit` or `loss` colour with its sign), net points, trades with `<long> ▲ · <short> ▼` counted from the run's trades, win rate, avg R, profit factor, expectancy (USD), max drawdown (USD and %), max losses in a row, and worst day (USD and its broker day), each formatted by `DESIGN.md` Do's, with `—` for a null metric. (covers `B2.5`, `B1.26`, `BTS-1.8`, `BTS-1.36`) *Changed after this spec was done, by B3-live-view AC-18, AC-19, 2026-12-14: while a live or signal run is `running`, Net P&L reads `Net P&L, closed trades`, `Open P&L` follows it, trades read `<closed> closed · 1 open`, and `Running for <length>` comes last.* *Changed after this spec was done, by B1-independent-positions AC-32, 2026-12-17: a hedging run also shows Max open positions and Peak open risk.*
- **AC-18** WHEN the Run details tab is open, the run viewer shall show four groups: Run record (broker profile, engine version, strategy type and version, app version, config hash, data snapshot, reference dataset versions, same-bar rule, seed, requester, created time, rerun of), Account and costs (starting and final balance, commission, swap, gross profit and gross loss), Data quality (the bar count of each timeframe the run read, from the record's `timeframes`, or `bars` for a run stored before them; trading calendar version; gaps each with start, end and length; outlier bars; closed weekdays; unknown days; days after the calendar) and Parameters (each config key with its value), with `—` for a field the record, metrics or `quality.json` does not hold. (covers `B2.5`, `B1.27`, `BTS-1.10`) *Changed after this spec was done, by fixes-2026-12-13 AC-12 (D-4), 2026-12-13: Parameters lists each config key except `period`, so the only period shown is the one the run ran on.* *Changed after this spec was done, by run-origin-2026-12-13 AC-6, AC-13, 2026-12-13: Run details opens with the origin block (Edited from), then Parameters with one row per leaf key, then the other groups.*
- **AC-19** The run viewer shall show the tier badge of `B2-run-viewer` AC-26 beside the title on every layout that shows the key stats. (covers `B2.5`, `BTS-1.21`, `BTS-1.36`)

### Tabs and tables

- **AC-20** The run viewer shall show tabs Trades · Orders · Signals · Log · Run details under the chart, each of the first four with its row count in muted text, the Log tab also with `⚠ <n>` for warnings and `✕ <n>` for errors when not 0; Trades shall be open first. (covers `B2.8`, `B2.13`, `BTS-1.35`) *Changed after this spec was done, by B3-drift-check AC-1, 2026-12-15: a live or signal run's viewer shows Trades · Orders · Signals · Log · Drift · Run details.* *Changed after this spec was done, by B5-trade-breakdown AC-14, 2026-12-22: a Breakdown tab follows the Log tab.*
- **AC-21** WHEN the Trades tab is open, the run viewer shall show 50 trades a page with columns #, direction (`▲ Long` or `▼ Short`), entry time, entry, exit time, exit, volume, points, P&L USD, R and exit reason, with `⚠ ambiguous` after the reason of a flagged trade. (covers `B2.8`, `BTS-1.35`) *Changed after this spec was done, by B1-independent-positions AC-33, 2026-12-17: Position and Tag columns follow the exit reason where any trade has a value.*
- **AC-22** WHEN the Orders tab is open, the run viewer shall show 50 order rows a page with columns order ID, time, event, type, side (`▲ Buy` or `▼ Sell`), volume, price, SL, TP, expires, fill price and reason. (covers `B2.8`, `BTS-1.35`) *Changed after this spec was done, by B1-independent-positions AC-33, 2026-12-17: Position and Tag columns follow the reason where any order row has a value.*
- **AC-23** WHEN the Signals tab is open, the run viewer shall show 50 signals a page with columns #, time, name, price and text. (covers `B2.8`, `BTS-1.35`)
- **AC-24** WHEN the Log tab is open, the run viewer shall show a level control Info · ⚠ Warning · ✕ Error, Info first and selected, each with the number of rows it shows, and 50 rows a page of the log at the selected level or above, with columns bar time, level (`Info` muted, `⚠ Warning` in `warning`, `✕ Error` in `error`), source, message and related (`Trade #n`, `Order #n`, `Signal #n` or `—`) (D-4). (covers `B2.13`, `BTS-1.46`) *Changed after this spec was done, by B3-live-view AC-4 (D-5), 2026-12-14: a live or signal run's log shows newest first.*
- **AC-25** WHEN the admin picks another level in the Log tab, the run viewer shall show the first page of the log at that level or above. (covers `B2.13`, `BTS-1.46`)
- **AC-26** WHEN the admin clicks a trade row, or presses Enter on it, the chart shall move to that trade as › does in `B2-run-viewer` AC-61, and the row shall stay highlighted until another row is clicked. (covers `B2.8`, `BTS-1.35`) *Changed after this spec was done, by B6-table-navigation AC-14, AC-24 (D-2, D-3), 2026-12-12: a click on a trade's chart bar, and ‹ or › going to a trade, also move the highlight to that trade's row.*
- **AC-27** WHEN the admin clicks an order, signal or log row, or presses Enter on it, the chart shall centre its view on the row's time with 10 chart bars on each side, as AC-61 does for a trade that enters and exits at that time, and the row shall stay highlighted. (covers `B2.8`, `B2.13`, `BTS-1.35`, `BTS-1.46`) *Changed after this spec was done, by B6-chart-jumps AC-1, AC-4 (D-1, D-2), 2026-12-12: 10 bars of the run's highest timeframe on each side, counted along the bars.*
- **AC-28** The Log tab shall show in a row's related cell `Trade #<n>`, `Order #<n>` or `Signal #<n>` for the row's `trade`, `order_id` or `signal`, and `—` for a row with none. (covers `B2.13`)
- **AC-29** The tables shall show times in the browser's zone as `YYYY-MM-DD HH:MM`, named once above them (`Times in <zone> · click a row to show it on the chart`), and prices in the instrument's digits. (covers `B2.8`)

### Empty, old and failing

- **AC-30** IF the run has no trades, THEN the Trades tab shall show `No trades in this run.` and a link `Open signals ›` that opens the Signals tab. (covers `B2.8`)
- **AC-31** IF the run has no order rows or no signals, THEN that tab shall show `No orders in this run.` or `No signals in this run.` (covers `B2.8`)
- **AC-32** IF the log endpoint answers `recorded: false`, THEN the Log tab shall show `This run was stored before run logs. Its data quality is in Run details.` and no level control. (covers `B2.13`)
- **AC-33** IF the log is recorded and has no rows, THEN the Log tab shall show `Nothing logged: the run met no warnings or errors.` (covers `B2.13`, `BTS-1.46`)
- **AC-34** IF a tab's request fails, THEN that tab shall show an error strip with the reason, the HTTP status and Retry, and the rest of the viewer shall stay as it is. (covers `B2.8`)

### Phone layout

- **AC-35** WHILE the viewport is narrower than 768 px **[P]**, the run viewer shall show one column: title, tier and status; the warning strip; the Net P&L headline with points and trades under it; the chart edge to edge; a Statistics grid of two columns with the other key stats of AC-17 and the final balance; then the tabs. (covers `B2.10`, `BTS-1.43`)
- **AC-36** WHILE the viewport is narrower than 768 px, the chart header shall show `<symbol> · <chart timeframe>`, `#<n> of <N>` after ‹ or › or a trade row has selected trade n, ‹ and ›, and a Legend button that opens the legend in a bottom sheet over the page. (covers `B2.10`, `BTS-1.43`) *Changed after this spec was done, by B6-table-navigation AC-17, 2026-12-12: a click on a trade's chart bar also selects trade n.*
- **AC-37** WHILE the viewport is narrower than 768 px, the tab row shall scroll sideways and each table shall show two-line rows: trades as `#n ▲/▼ <direction> · <exit reason>` and P&L, then `<entry> → <exit>` and `<points> pts · <R>`; orders as `#<order ID> ▲/▼ <side> <type> · <event>` and price, then time and volume; signals as name and price, then time and text; log rows as level glyph and message, then time and source. (covers `B2.10`, `BTS-1.43`, `BTS-1.46`)
- **AC-38** WHILE the viewport is narrower than 768 px, every button, tab, row and level segment shall be at least 44 px tall, and the page shall not scroll sideways from 360 px wide. (covers `B2.10`, `BTS-1.43`)

### Deleting a run

- **AC-39** WHEN `DELETE /api/v1/runs/{run_id}` names a stored run, the API shall remove the run's row from the run index and its folder, then answer 204; after it, `GET /api/v1/runs/{run_id}` shall answer 404, and the run shall be in no list or tier count of `B2-run-viewer` AC-1 and AC-2 (D-5). (covers `B2.14`, `BTS-1.47`) *Changed after this spec was done, by B3-live-runner AC-47, 2026-12-14: a live or signal run that is `running` is not deleted; the API answers 409 naming it.*
- **AC-40** IF `DELETE /api/v1/runs/{run_id}` names an ID that is not a run ID or no stored run, THEN the API shall answer 404 and delete no stored run. (covers `B2.14`)
- **AC-41** IF removing the run fails, THEN the API shall answer 500 with `delete failed: <reason>`, and the run shall either still open and be listed as before, or be in no list and answer 404 (D-5). (covers `B2.14`)
- **AC-42** WHEN `GET /api/v1/access` is called, the API shall answer 200 with `{"writes": true}`; the public proxy of `B2-run-viewer` D-2 shall answer it 404, as it answers every path off its allowlist (D-5). (covers `B2.14`, `BTS-1.47`) *Changed after this spec was done, by B6-open-access AC-1, AC-4 (D-1), 2026-12-14: holds only where `PUBLIC_ACCESS` is `read-only`, empty or absent; with `open` the proxy passes every request to `api`.*
- **AC-43** WHILE `GET /api/v1/access` answers `{"writes": true}`, the run viewer shall show an outline `Delete…` button in the title row; otherwise it shall show none. (covers `B2.14`, `BTS-1.47`)
- **AC-44** WHEN the admin presses `Delete…`, the run viewer shall open a dialog `Delete run <run_id>?` with `This removes the run and its files. Its link will open Not found. Backups keep it until they rotate.`, a Cancel button and a `Delete run` button. (covers `B2.14`, `BTS-1.47`)
- **AC-45** WHEN the admin confirms the dialog and the API answers 204, the run viewer shall open the Runs page of the run's strategy type. (covers `B2.14`, `BTS-1.47`)
- **AC-46** IF the delete request fails, THEN the dialog shall stay open and show the reason and the HTTP status, with the run unchanged on the page. (covers `B2.14`)
- **AC-47** WHEN a `DELETE` request reaches the public proxy, the proxy shall answer 405 and pass nothing on (`B2-run-viewer` D-2). (covers `B2.14`, `BTS-1.47`) *Changed after this spec was done, by B6-open-access AC-1, AC-4 (D-1), 2026-12-14: holds only where `PUBLIC_ACCESS` is `read-only`, empty or absent; with `open` the proxy passes every request to `api`.*
- **AC-48** The MCP server shall expose no tool that deletes a run. (covers `B2.14`, `BTS-1.47`)

### Languages and server

- **AC-49** The run viewer shall show every label, tab, empty text, dialog, level and source name of this spec in English and Russian by the language switch (`B2-run-viewer` B2.12), and log messages as stored. (covers `B2.13`, `BTS-1.46`)
- **AC-50** WHEN `./deploy.sh server` has exited 0, a run link that `./bt.sh server run strategies/margin_zone_e50/eurusd_c.json --from 2022-02-02 --to 2022-04-29` prints shall open over HTTPS on a desktop browser and on a phone with the key stats, the four tables, the Log tab and Run details, in English and with `?lang=ru` in Russian, and with no `Delete…` button. (covers `B2.5`, `B2.8`, `B2.10`, `B2.13`, `B2.14`, `BTS-1.43`)


### Added in planning (2026-12-12)

- **AC-51** WHEN `GET /api/v1/runs/{run_id}` names a run whose folder holds `quality.json`, the answer shall hold `quality`, the file's content unchanged; a run stored without it shall answer without `quality`. (covers `B2.5`, `BTS-1.46`)
- **AC-52** WHEN `DELETE /api/v1/runs/{run_id}` names an ID whose folder an earlier failed `DELETE` left in `runs/.partial/`, the API shall remove that folder and answer 404 (D-5). (covers `B2.14`)

### Added in implementation (2026-12-12)

- **AC-53** IF the log is recorded and has rows but none at the selected level, THEN the Log tab shall show `No rows at this level.` (Russian `На этом уровне записей нет.`) instead of AC-33's text, which stays for a log with no rows at all (founder, 2026-12-12, review finding R1.1). (covers `B2.13`, `BTS-1.46`)

## 6. Edge cases

- 6.1 A run with no trades → every trade metric shows `—`, trades `0`, no strip unless the log or quality says so (AC-17, AC-30).
- 6.2 A run stored before `B1-execution` (no `orders.parquet`, no `signals.parquet`) → those tabs show their empty texts (AC-31); its trades have `ambiguous` false and `r` null.
- 6.3 A run stored before `B1-market-data` (no `quality.json`) → Data quality fields show `—`; the strip counts only log rows.
- 6.4 A run with no `metrics.json` keys added after `B1-walking-skeleton` → those stats show `—` (AC-17).
- 6.5 The 5-year `sample_ma_cross/eurusd_m1` run, 166,874 order rows → the Orders tab reads one page at a time (AC-4).
- 6.6 FX history with holes on most days (`docs/guides/data-sources.md` 1.6) → thousands of gap rows; the log pages them and the strip counts them.
- 6.7 A last page with fewer rows than 50, or an `offset` past the end → the rows there, possibly none, and the right `total`.
- 6.8 A run deleted while someone has it open → their next request answers 404; the open tab shows its error strip (AC-34); a reload shows Not found (`B2-run-viewer` AC-43).
- 6.9 A run another run names in `rerun_of` is deleted → the other run is unchanged; its Run details still names the deleted ID.
- 6.10 Two `DELETE` requests for one run at once → one answers 204, the other 204 or 404; nothing else is removed.
- 6.13 A delete that removed the index row and moved the folder but failed to remove it → the run answers 404 and is in no list; the next `DELETE` of that ID removes the leftover (AC-52).
- 6.14 A log of only Info rows with ⚠ Warning or ✕ Error selected → `No rows at this level.`, not `Nothing logged…` (AC-53).
- 6.11 A row clicked while the chart's range is still loading → the view moves and the range loads as for ‹ › (`B2-run-viewer` AC-28). *Changed after this spec was done, by B6-chart-jumps 6.3, 2026-12-12: the view stays until the jump's own load arrives, then moves once.*
- 6.12 Russian labels run 20–30% longer → tabs and stats wrap or scroll; nothing clips (`DESIGN.md` Overview).

## 7. Non-functional requirements

- 7.1 Performance: a page of trades, orders, signals or log for the 5-year `sample_ma_cross/eurusd_m1` run answers within 1 s **[P]** on the server, within the `api` service's 300 MiB memory budget (`B2-run-viewer`).
- 7.2 Performance: writing `log.parquet` adds no more than 2% **[P]** to a run's time for that run.
- 7.3 Accessibility: tabs, rows, level segments, the Delete dialog and the bottom sheet work from the keyboard with the 2 px focus outline; every level and direction pairs a glyph or word with its colour (`DESIGN.md`).
- 7.4 Security: deleting needs the SSH tunnel; the public proxy refuses it (AC-47) and MCP has no such tool (AC-48).

## 8. Inputs (provenance)

- 8.1 Run metrics — [reused: `B1-run-store` `metrics.json`]
- 8.2 Run record and its versions — [reused: `B1-run-store` `record.json`]
- 8.3 Trades, orders, signals — [reused: `B1-execution` `trades.parquet`, `orders.parquet`, `signals.parquet`]
- 8.4 Data quality — [reused: `B1-market-data` `quality.json`]
- 8.5 Run log — [deterministic: `bt run`'s quality check, trades and warning lines, written as `log.parquet`]
- 8.6 Tier — [reused: `B2-run-viewer` AC-1]
- 8.7 Deleting — [deterministic: the run folder and the SQLite run index]

## 9. Untrusted inputs

- 9.1 Signal names and texts, order reasons and config values come from strategy code and configs in the repo, and log messages from the engine — shown as text only (React escaping), never as HTML or links, and never run.
- 9.2 The run ID in the path or a `DELETE` request — must match the run ID pattern before any file or index access (AC-8, AC-40); a path outside the runs root is never built from it.
- 9.3 `limit`, `offset`, `level` — validated by the API (AC-7).

## 10. Decisions

- **D-1** **[P]** `bt run` keeps the run's log as `log.parquet` in the run folder: one row per gap, outlier, closed weekday and ambiguous trade, and one per other warning line it prints; runs stored before have none and are not backfilled. Why: the run folder is the source of truth (ARCH-2.6) and other run tables are Parquet read in pages; per-issue rows let a click show each one on the chart. Rejected: building the log at read time from `quality.json` and the trades — the other warning lines are printed and never stored; JSON lines — no columnar paging like the other run files.
- **D-2** **[P]** Log messages are stored as English text and shown as stored; only levels, sources and labels are translated. Why: `DESIGN.md` keeps API texts in English; the live log of B3 writes messages from MT5 too. Rejected: message codes with parameters translated by the UI — a code registry and two texts for every new message, for a log read mostly by the admin.
- **D-3** **[P]** Tables page on the server: `trades` and `orders` take an optional `limit` and `offset` and keep answering every row without them, so the chart does not change; `signals` and `log` always page. No column sorting. Why: 166,874 order rows in one run (`B2-run-viewer` D-5). Rejected: paging whole lists in the browser — the size `B2-run-viewer` D-5 measured; new table-only endpoints — two shapes of one resource. *Replaced by B6-table-navigation D-1, 2026-12-12, for sorting by # only.*
- **D-4** **[P]** The Log tab filters by minimum level, Info · Warning · Error, so a level shows its rows and every row above it (founder, 2026-12-12: "a way to change level"). This replaces the All · Warnings · Errors control of `DESIGN.md` Components; `implement` updates `DESIGN.md`. Why: the usual meaning of a log level, and Info rows (closed weekdays) can be many. Rejected: one exact level per segment — hides errors when reading warnings.
- **D-5** **[P]** `DELETE /api/v1/runs/{run_id}` removes the run's index row and its folder for good, with no trash; `api` mounts `runs` read-write and opens the run index read-write only to delete. One SQLite transaction removes the index row and renames the folder into `runs/.partial/<run_id>`, which nothing reads, and commits only after the rename; then the folder is removed (founder, 2026-12-12). Deleting works only behind the SSH tunnel: the public proxy refuses any method but `GET` and `HEAD` (`B2-run-viewer` D-2), and the UI shows `Delete…` only where `GET /api/v1/access` answers, a path off the proxy's allowlist. MCP never deletes runs. `implement` adds to ARCH-4.7's exception "MCP never deletes runs (B2.14)" and to `main-spec` 2.4 "a run is deleted only whole (B2.14)". This replaces `B2-run-viewer` D-4 and AC-4 for deleting only. Why: the founder asked for deleting from the UI (2026-12-12); with no login (BTS-1.30), the tunnel is the only gate; backups keep deleted runs until they rotate (`B1-run-store` D-8). Rejected: removing the row and the folder one after the other — a failure between them leaves a run that opens but is not listed, or the reverse; a trash folder or a `deleted` flag — a hidden state every list, reindex and tier count would have to know; showing `Delete…` everywhere and failing on the public host — traders open public links and would see a button that never works; a CLI only — the founder asked for the viewer. *Replaced in part by run-origin-2026-12-13 D-3, 2026-12-13: `api` also writes a run's `record.json` and its index row to rename the run on Save as config… (AC-14).*
- **D-6** **[P]** The phone layout starts below 768 px wide. Why: the design's phone frame is 390 px and its desktop 1440; 768 keeps tablets on the desktop layout. Rejected: 640 — large phones in landscape would get the desktop layout.

## 11. Open questions

_None._
