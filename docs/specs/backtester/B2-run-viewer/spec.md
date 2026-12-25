# B2: Run viewer: strategy and run lists, full chart with range loading, legend, languages, public read-only links

- Status: done
- Stage: `B2.1`, `B2.2`, `B2.4`, `B2.6`, `B2.12` — Done when: "every run opens on the server from its link, on desktop and phone, with its chart, toggleable chart elements, tables and stats, in English and Russian; the data view shows coverage and gaps."
- Supersedes: `B1-minimal-chart` D-6 (D-1)
- Changed later: B6-crowded-markers (2026-12-12, after this spec was done): AC-90, AC-91, 6.8, 6.9
- Changed later: B6-chart-jumps (2026-12-12, after this spec was done): AC-28, AC-61, D-1
- Changed later: B6-table-navigation (2026-12-12, after this spec was done): AC-63
- Changed later: fixes-2026-12-13 (2026-12-13, after this spec was done): AC-35
- Changed later: B6-one-paint (2026-12-13, after this spec was done): AC-65, AC-68
- Changed later: run-origin-2026-12-13 (2026-12-13, after this spec was done): AC-4
- Changed later: B6-open-access (2026-12-14, after this spec was done): D-2, AC-46, AC-47, AC-57
- Changed later: B3-live-view (2026-12-14, after this spec was done): AC-2, AC-24, AC-26
- Changed later: B1-independent-positions (2026-12-17, after this spec was done): AC-5
- Changed later: A0-skeleton (2026-12-25, after this spec was done): AC-45, AC-46, AC-47, AC-57, 6.14, D-2

## 1. Problem and motivation

- 1.1 A run opens only from the link `bt run` prints (`B1-minimal-chart`). Nothing lists strategies or runs, so the admin (the founder) can't find an older run (BTS-1.31).
- 1.2 The chart draws candles, entry and exit markers and `line`/`level` values only. Zones, markers, final values (`B1-strategy-sdk` D-9–D-11), pending orders and stops (`B1-execution` AC-34) are stored but not drawn. Nothing can hide a crowded element (BTS-1.34), and there is no equity curve (BTS-1.8).
- 1.3 A run over 200,000 bars is refused (`B1-minimal-chart` D-6), so a 5-year M1 run (about 1.8 M bars) has no chart at all (B2.4).
- 1.4 `GET /api/v1/runs/{id}/trades` answers 500 for any run with a `stop_loss` or `take_profit` exit: its response model still allows only `signal` and `end_of_run` (found 2026-12-11). Every run of a strategy with stops fails to open.
- 1.5 The server is reached only through the SSH tunnel (ARCH-6.10). Links don't open on a phone or for anyone the assistant sends them to (BTS-1.43, ARCH-5.4); `main-spec` 6.7 leaves the choice to this spec.
- 1.6 The interface is English only; traders read Russian (BTS-1.45).
- 1.7 Found after the first release (founder, 2026-12-11): a zoom step, by wheel or by − and +, sometimes jumps the view to an unexpected time or to a far closer zoom, down to inside one bar; after a few zooms the element marks vanish and never come back; ticking a legend row shifts the view a little.
- 1.8 The marker tooltip shows only the strategy's text. `margin_zone_e50` records its Daily close ● with no text except `True` or `False` on a cross, so the tooltip reads empty and never says what the dot is.
- 1.9 Only the run ID cell of a History row opens the run. The legend has Show all but no Hide all. Nothing shows the zoom level. A price-axis drag turns auto-scale off with no visible way back (only a double-click on the axis), no limit, and can drag the picture out of sight.
- 1.10 The chart answer holds only the element values inside its range (AC-11). At a close zoom a `line` recorded once per H4 bar gets one point or none, which draws nothing, a ZigZag recorded only on a new pivot disappears, and a zone starts part-way across the view (found while planning, 2026-12-11).
- 1.11 Found after the B6 release (founder, 2026-12-12): after a zoom, the time under a still pointer sometimes moves a few bars once the new range loads (AC-93), and trade markers sit 1 to 3 bars after their trade's bar.

## 2. Goals

- 2.1 A Runs page: strategy types → their strategies with tiers → the runs, each opening the viewer (B2.2, BTS-1.31).
- 2.2 The run viewer's header and full chart: every element kind with used and final values, entries, exits, initial stops and targets, pending orders, equity and drawdown panes, and a legend that hides each of them (B2.2, B2.6).
- 2.3 Range loading: the chart loads only the time range it shows, at a timeframe the server picks, so a 5-year M1 run stays responsive (B2.4, D-1).
- 2.4 English and Russian, light and dark, switched in the top bar (B2.12).
- 2.5 Run links that open read-only from anywhere over HTTPS, while writes and MCP stay behind the tunnel (D-2).
- 2.6 Fix the trades endpoint (1.4).
- 2.7 A view that stays where the admin put it: through range loads, timeframe changes, wheel zoom and legend toggles, with every element still drawn (1.7).
- 2.8 Visible zoom and price-scale state with one-click resets, a tooltip that names each marker, a clickable History row and Hide all (1.8, 1.9).

## 3. Non-goals

- 3.1 `BTS-1.8` — the key stats and the trade list belong to `B2-run-panels` (B2.5, B2.8); this spec draws only the equity curve.
- 3.2 The warning strip, the key-stats row, the Trades · Orders · Signals · Log · Run details tabs, the phone layout and the Data page — `B2-run-panels` (B2.5, B2.8–B2.10, B2.13). The viewer here still renders from 360 px wide without horizontal page scroll (skill `react-spa` rule 10); the designed phone layout comes there.
- 3.3 Rerun, Save as config…, New backtest…, Start live… and the Launch page — B4 (B4.16, B4.17) and B3.
- 3.4 Live now, the Kind and Status columns and run states other than completed — only completed historical runs are stored (`B1-run-store` 3.5); they come with B3 and B4.
- 3.5 `BIZ-7.4` — unguessable links matter for pages with a trader's own data, which `agents` serves (A stages). Runs are visible to everyone (BTS-1.22) and listed on the public Runs page, so a run link needs only its run ID (AC-26).
- 3.6 Later: the Symbol, Kind, Requester and Period filters on the Runs page; `?t=` to open a run at a time; highlighting an element on legend hover; a manual chart timeframe switch; saving legend choices; the drawer behind the viewer's left rail (`DESIGN.md` Known Gaps); saving the zoom or a manual price scale across reloads.
- 3.7 Clearer marker texts for `margin_zone_e50` (its `True` and `False`) — the strategy's own data, changed by its spec (`B1-mz-e50-core`), not by the viewer.

## 4. User stories

- 4.1 As the admin, I open `https://<server-ip>.sslip.io/` on my phone, pick `margin_zone_e50`, then `eurusd_c` (rare · 4), then its newest run, and see its zones, E50 levels, ZigZag with the dashed final ZigZag where the candidate moved, and the limit orders it placed.
- 4.2 As the admin, I open a 5-year M1 run, press Whole run and see D1 candles; I zoom into one week and the chart turns to M5, then M1, without a reload.
- 4.3 As a trader, I open the run link the assistant sent with `?lang=ru` and read the interface in Russian.
- 4.4 As the admin, I stretch the price axis to read a narrow zone, see `Price 3.2×`, and press Auto to get the whole picture back.

## 5. Acceptance criteria

### API: lists

- **AC-1** WHEN `GET /api/v1/strategies` is called, the API shall answer 200 with `{"types": [...]}`: one entry per strategy type in the registry or the run index, sorted by type, with `type`, `version` (null for a type no longer in the registry), `runs` (its indexed runs) and `strategies`, sorted by name: each with `name` (`-` for an empty name, `B1-run-store` AC-55), `config` (`strategies/<type>/<name>.json`, or null when no such file exists), `runs` (distinct `record_sha256`) and `tier` (`untested`, `rare` or `popular`), counted as `bt tiers` counts them with the same `BT_TIER_N` (`B1-run-store` AC-36, AC-37). (covers `B2.2`, `BTS-1.31`, `BTS-1.21`)
- **AC-2** WHEN `GET /api/v1/runs` is called with any of `type`, `strategy` (a name), `limit` (1–200, default 50) and `offset` (default 0), the API shall answer 200 with `{"runs": [...], "total": <n>}`: the indexed runs matching every filter given, newest first, each with `run_id`, `created_utc`, `type`, `strategy` (`-` for an empty name, as in AC-1; the filter `strategy=-` selects those runs), `symbol`, `timeframe`, `first_day`, `last_day`, `requester`, `trades` and `net_usd`, and `total` the number matching before paging. (covers `B2.2`, `BTS-1.31`) *Changed after this spec was done, by B3-live-view AC-17, AC-28, AC-29 (D-4, D-6), 2026-12-14: each row also holds `position` and `terminal_off_since` (null for a run that is not `running`), and the list takes `running` (`true` only running runs, `false` none of them).*
- **AC-3** IF the run index can't be opened or read, THEN `GET /api/v1/strategies` and `GET /api/v1/runs` shall answer 503 with `run index unavailable`, and the run endpoints of AC-5–AC-15 shall answer as they do with it. (covers `B2.2`)
- **AC-4** The `api` service shall mount the `runs` volume read-only, open the run index only as a read-only SQLite connection (D-4), and read the strategy configs from the image, and no endpoint shall write to the run index, a run folder or a config. (covers `B2.2`, `ARCH-6.6`) *Changed after this spec was done, by run-origin-2026-12-13 AC-14 (D-3), 2026-12-13: `api` mounts `runs` and the index read-write, and writes a run's `record.json` and index row to rename it on Save as config….*

### API: one run

- **AC-5** WHEN `GET /api/v1/runs/{run_id}/trades` names a run with any stored exit reason (`signal`, `stop_loss`, `take_profit`, `end_of_run`), the API shall answer 200 with every trade, each with the keys of `B1-minimal-chart` AC-13 plus `initial_sl` and `initial_tp` (null where the trade had none or the run was stored before `B1-execution`). (covers `B2.2`, `BTS-1.32`) *Changed after this spec was done, by B1-independent-positions AC-30, 2026-12-17: each trade also holds `position_id` and `tag`.*
- **AC-6** WHEN `GET /api/v1/runs/{run_id}` names a run whose `record.json` holds `strategy.name` and `requester`, the answer's `record` shall hold them too. (covers `B2.2`)
- **AC-7** WHEN `GET /api/v1/runs/{run_id}/orders` names a stored run, with `type` given zero or more times, the API shall answer 200 with `{"orders": {...}}`: one list per column of `orders.parquet` (`B1-execution` AC-34), all of equal length, holding the rows in file order whose `type` is one of those given (every row without `type`), with `time` and `expires` as integer Unix seconds (UTC) or null; a run without `orders.parquet` gets empty lists (D-5). (covers `B2.2`, `BTS-1.32`)
- **AC-59** The orders endpoint shall answer every row of a 5-year M1 run's `orders.parquet` (166,874 rows for `strategies/sample_ma_cross/eurusd_m1.json` 2021–2025) and keep `api` within its 300 MiB budget (`B0-deploy-skeleton` 7.5) while it does (D-5). (covers `B2.4`)
- **AC-60** IF a `type` value of the orders endpoint is not `market`, `limit`, `stop`, `close` or `position`, THEN the API shall answer 422 with `unknown order type: <value>`. (covers `B2.2`)
- **AC-8** WHEN `GET /api/v1/runs/{run_id}/equity` names a stored run, the API shall answer 200 with `{"time": [...], "balance": [...], "drawdown_usd": [...]}` from `equity.parquet` in file order, times as integer Unix seconds (UTC); a run without `equity.parquet` gets empty lists. (covers `B2.2`, `BTS-1.8`)

### API: chart by range

- **AC-9** WHEN `GET /api/v1/runs/{run_id}/chart` is called with `from` and `to` (integer Unix seconds), the API shall answer with the chart `timeframe`: the run's lowest timeframe if `(to − from)` is at most 20,000 of its bars, else the lowest of `M5`, `M15`, `M30`, `H1`, `H4`, `D1` above it for which `(to − from) / <its length>` is at most 20,000 (D-1). (covers `B2.4`)
- **AC-10** WHEN the chart timeframe is the run's lowest, the chart endpoint shall answer the stored bars of that timeframe whose open time is in `[from, to)`. (covers `B2.4`)
- **AC-53** WHEN the chart timeframe is above the run's lowest, the chart endpoint shall answer the bars of that timeframe whose open time is in `[from, to)`, built from the run's stored lowest-timeframe bars in broker server time through the run's broker profile, by the rule the price cache uses (`B1-market-data` D-2) with one exception: at a DST fall-back, an `M5`, `M15` or `M30` chart timeframe merges the repeated server hour into one bar per open time (the first open, the highest high, the lowest low, the last close), where `BarBuilder` starts a second bar with the same open time, because the chart takes only strictly rising bar times. (covers `B2.4`)
- **AC-11** WHEN the chart endpoint answers, each entry of `elements` shall hold the element's `name`, `kind`, `has_final` (whether the run has any `final` row for it) and its `used` and `final` values in the range, as columns `time` plus `value` (`line`, `level`), `low` and `high` (`zone`), or `value` and `text` (`marker`), with a removed final value as null. Each value's time is its step time minus the run's lowest timeframe's length (`B1-strategy-sdk` AC-41), and on a higher chart timeframe it is the open time of the chart bar holding that time, keeping only the last value per bar for `line`, `level` and `zone` and every `marker` (D-1). Elements come in declaration order, and `line`, `level` and `zone` elements also carry their values at the range's edges (AC-95). (covers `B2.2`, `BTS-1.32`, `BTS-1.33`)
- **AC-12** WHEN the chart endpoint is called without `from` or `to`, it shall use the run's first bar's open time or the end of its period in their place. (covers `B2.4`)
- **AC-13** IF `from` is not below `to`, or no timeframe up to `D1` meets AC-9, THEN the chart endpoint shall answer 422 with `bad range: <from>–<to>` or `range too long for one chart: <from>–<to>`. (covers `B2.4`)
- **AC-72** IF the chart timeframe is above the run's lowest and no loaded broker profile has the run's `broker_profile.id` (profiles match by id only), THEN the chart endpoint shall answer 503 with `no broker profile <id>`. (covers `B2.4`)
- **AC-14** WHEN the chart endpoint names a run stored before `B1-strategy-sdk`, it shall answer its elements as `line` elements with `used` values only and `has_final` false. (covers `ARCH-5.4`)
- **AC-15** The chart endpoint shall answer any range of a 5-year M1 run with at most 20,000 bars and keep `api` within its 300 MiB budget (`B0-deploy-skeleton` 7.5) while it does. (covers `B2.4`)

### App shell, languages and theme

- **AC-16** The web UI shall show a top bar with `backtester`, the Runs link, a language switch `EN · RU` and a theme toggle on every page. (covers `B2.1`, `B2.12`)
- **AC-17** WHEN a page opens, the web UI shall use the language of `?lang=en|ru` if present, else the one saved in the browser, else Russian when the browser's first language starts with `ru`, else English. (covers `B2.12`, `BTS-1.45`)
- **AC-18** WHEN the admin switches the language, the web UI shall show every interface text in that language without a reload and save the choice in the browser. (covers `B2.12`, `BTS-1.45`)
- **AC-19** The web UI shall translate only its own texts: numbers, times, symbols, strategy, element and parameter names, and texts from the API shall be shown as they come in both languages. (covers `B2.12`, `BTS-1.45`)
- **AC-20** IF the Russian dictionary lacks a key the English one has, THEN `./check.sh` shall fail (`backtester/main-spec` 4.7.6). (covers `B2.12`)
- **AC-21** WHEN a page opens, the web UI shall use the theme saved in the browser, else the device's `prefers-color-scheme`. (covers `B2.1`)
- **AC-54** WHEN the admin presses the theme toggle, the web UI shall switch between light and dark, chart colours included, and save the choice in the browser. (covers `B2.1`)

### Runs page

- **AC-22** WHEN `/` opens, the web UI shall open `/strategies`. (covers `B2.1`, `BTS-1.31`)
- **AC-23** WHEN `/strategies`, `/strategies/<type>` or `/strategies/<type>/<name>` opens, the Runs page shall list on the left each type of AC-1 with `v<version> · <runs> runs` and its strategies with a tier badge `untested`, `rare · <n>` or `popular · <n>`, mark the one the path names, and filter the list by a text box on type and strategy names. (covers `B2.2`, `BTS-1.31`, `BTS-1.21`)
- **AC-24** WHEN the Runs page opens, it shall show a History table of the runs of AC-2 for the type and strategy the path names (all runs for `/strategies`), with the columns Created, Strategy, Symbol · TF, Period, Requester, Trades, Net, USD and Run, 50 per page, newest first, each row opening `/runs/<run_id>` (AC-73). (covers `B2.2`, `BTS-1.31`) *Changed after this spec was done, by B3-live-view AC-24, 2026-12-14: History adds Kind after Created and Status after Kind, and leaves out `running` live and signal runs, which the Live now table lists (AC-21).*
- **AC-25** IF the History table has no runs, THEN the Runs page shall show `No runs yet` and `bt run prints a link to each new run.` in its place. (covers `B2.2`)

### Run viewer

- **AC-26** WHEN `/runs/<run_id>` opens for a stored run, the run viewer shall show the breadcrumb `Runs / <type> / <name>` linking to the Runs page, the title `<type> v<version> · <symbol> · <name>` with the strategy's tier badge and `✓ Completed`, and a meta line with `Backtest · ` and the run's timeframes from `record.timeframes`, comma-separated (`record.timeframe` for a run stored without them), the period of `B1-minimal-chart` AC-23, `Times in <zone>`, the run ID and `Requested by <requester> · <created, local>`. (covers `B2.1`, `B2.2`, `BTS-1.11`, `BTS-1.21`) *Changed after this spec was done, by B3-live-view AC-9, AC-10 (D-3), 2026-12-14: a live or signal run shows its status in place of `✓ Completed`, and `Live · ` or `Signal · ` and `Started <start>` in the meta line in place of `Backtest · ` and the period.*
- **AC-27** WHEN the run viewer opens a run, the chart shall show the whole period, loaded through AC-9 with `from` and `to` one visible width before and after the visible range. (covers `B2.2`, `B2.4`)
- **AC-28** WHEN the visible range changes by pan or zoom and leaves the loaded range or would change the chart timeframe of AC-9, the run viewer shall load the new range and redraw, keeping the bars it shows until the answer arrives. (covers `B2.4`) *Changed after this spec was done, by B6-chart-jumps AC-7 (D-4), 2026-12-12: a jump loads 4 days past its padded target.*
- **AC-29** The chart header shall show `<symbol> · <chart timeframe>` and the visible range's first and last day, with buttons ‹ and › that move the view to the previous or next trade (AC-61–AC-64), − that doubles the visible span (zooms out) and + that halves it (zooms in) around its centre (AC-65–AC-69), and Whole run, which shows the whole period. (covers `B2.2`, `B2.4`)
- **AC-61** WHEN ‹ or › moves the view to a trade, the chart shall show the trade's entry to its exit with half that span, and at least 10 chart bars, on each side. (covers `B2.2`) *Changed after this spec was done, by B6-chart-jumps AC-2, AC-4 (D-1, D-2), 2026-12-12: the padding is at least 10 bars of the run's highest timeframe, not of the chart timeframe, counted along the bars.*
- **AC-62** WHEN ‹ or › is pressed and the view is not one a ‹ or › press set with no pan or zoom since, the run viewer shall count from the visible range's centre: › goes to the first trade whose entry is after the centre (of equal entries, the first in the trades' order), ‹ to the last trade whose exit is before it (of equal exits, the last). (covers `B2.2`)
- **AC-63** WHEN ‹ or › is pressed and the view is the one the last ‹ or › press set, with no pan or zoom since, the run viewer shall go to the previous or next trade in the trades' order, so trades with equal times (zero-length or back-to-back) are each visited once. (covers `B2.2`) *Changed after this spec was done, by B6-table-navigation AC-16, 2026-12-12: after a click on a trade's chart bar selects trade n, with no pan or zoom since, ‹ and › also go to the previous or next trade from n.*
- **AC-64** IF no trade meets AC-62 or AC-63 for ‹ or ›, THEN the chart header shall disable that button. (covers `B2.2`)
- **AC-65** WHEN − is pressed, the run viewer shall double the visible span around its centre, or show the whole period if the doubled span would reach the whole period's length; Whole run is the widest view. (covers `B2.4`) *Changed after this spec was done, by B6-one-paint AC-6, AC-7 (D-2), 2026-12-13: − and Whole run keep the view and bars until the new view's answer arrives, then move once.*
- **AC-66** WHILE the visible span is the whole period's, the chart header shall disable −. (covers `B2.4`)
- **AC-67** IF a wheel or pinch zoom-out makes the visible range wider than the whole period, THEN the chart shall show the whole period. (covers `B2.4`)
- **AC-68** WHEN + is pressed, the run viewer shall halve the visible span around its centre. (covers `B2.4`) *Changed after this spec was done, by B6-one-paint AC-6, AC-9 (D-2), 2026-12-13: + keeps the view and bars until the new view's answer arrives, then moves once; a second press counts from the waiting view.*
- **AC-69** IF halving the visible span would leave fewer than 10 bars of the run's lowest timeframe, THEN the chart header shall disable +. (covers `B2.4`)
- **AC-30** WHEN the chart has loaded, it shall draw candles (up hollow, down filled), each trade's entry (▲ `buy` below the bar for a long, ▼ `short` above it for a short) and its exit (● `exit` at the exit price, joined to the entry by a thin solid line), on the chart bar holding each time. (covers `B2.2`, `BTS-1.32`)
- **AC-31** WHEN a trade has an initial stop loss or take profit, the chart shall draw it as a dashed line in `loss` or `profit` from the trade's entry to its exit. (covers `B2.2`, `BTS-1.32`)
- **AC-32** WHEN a limit or stop order is placed, the chart shall draw its price as a dashed line in `buy` or `short` by side, from `placed` to its `filled`, `cancelled`, `expired` or `rejected` event (a new segment from each `changed` price), labelled `BUY LMT`, `BUY STP`, `SELL LMT` or `SELL STP` and the price in the instrument's digits. (covers `B2.2`, `BTS-1.32`)
- **AC-33** WHEN the chart has loaded, it shall draw each element's used values by kind with colour `element <n>` by declaration order, wrapping after 5: `line` solid 1.5 px, `level` solid 1 px in steps, `zone` a fill at 12 % with a 1 px edge, `marker` ● at its value with the tooltip of AC-90 (`DESIGN.md` Chart). (covers `B2.2`, `B1.34`, `BTS-1.32`)
- **AC-34** WHERE an element has `final` values, the chart shall draw them in the element's colour by kind: `line` and `level` dashed 1 px with a removed final value as a break in that line, `zone` a dashed 1 px edge with no fill and a removed final value as a gap, and `marker` a hollow 1 px ring with the tooltip of AC-90 and a removed final value as nothing. (covers `B2.2`, `B1.35`, `BTS-1.33`)
- **AC-35** WHEN the run's equity has loaded, the run viewer shall show the panes `Equity, USD` (a step line of `balance`) and `Drawdown, USD` (an area of `−drawdown_usd` in `loss`) below the price chart, on its time axis, each point on the chart bar holding its time. (covers `B2.2`, `BTS-1.8`) *Changed after this spec was done, by fixes-2026-12-13 AC-13–AC-15 (D-3), 2026-12-13: the panes have a point on every loaded bar from the run's first equity row on, at the last row in that bar or before it, so they run flat after the last trade and between trades.*
- **AC-36** IF a run has no equity curve, THEN the run viewer shall show `No equity curve stored for this run.` in place of the panes. (covers `B2.2`)

### Legend

- **AC-37** The legend beside the chart shall list with a checkbox and a sample of its line or shape: under Trades, Buy entries, Short entries and Exits with their counts, Stop loss, take profit, and Pending orders with the number of limit and stop orders placed; under the type's name, each declared element in declaration order, with `has final` where `has_final` is true; under Panes, Equity and Drawdown. (covers `B2.6`, `BTS-1.34`)
- **AC-38** WHEN a legend row is unchecked or checked, the run viewer shall hide or show that item (for a pane, the whole pane) without loading data again. (covers `B2.6`, `BTS-1.34`)
- **AC-55** WHEN the run viewer opens, the legend shall have every row checked. (covers `B2.6`, `BTS-1.34`)
- **AC-56** WHEN the admin presses Show all, the legend shall check every row. (covers `B2.6`)
- **AC-39** WHILE a legend row is unchecked, its label shall be shown in `muted-foreground`. (covers `B2.6`)

### Viewer states

- **AC-40** WHILE the run or its first chart range is loading, the run viewer shall show skeletons in the shape of its layout, with no spinner. (covers `B2.2`)
- **AC-41** IF an endpoint gives no answer or answers 5xx, THEN the page shall keep its layout and show an error strip with `Could not load <what>: <HTTP status or "no answer">` and Retry, which repeats the failed requests. (covers `B2.1`, `B2.2`)
- **AC-70** IF a chart range after the first loaded one answers 422 or 404, THEN the run viewer shall keep the chart, its view and the legend, and show the error strip of AC-41, `Could not load chart: <status>`, with Retry. (covers `B2.2`, `B2.4`)
- **AC-71** IF the first chart range of a run answers 422 or 404, THEN the run viewer shall show the header and the answer's `detail` text in place of the chart and the legend, with no error strip. (covers `B2.2`)
- **AC-42** IF the path's run ID is not 26 characters of Crockford base32, THEN the run viewer shall show the Not found page with the ID, `This is not a run ID: a run link ends with 26 letters and digits. It may be cut off.` and a link Open Runs, with no API request. (covers `B2.1`, `BTS-1.11`)
- **AC-43** IF the run endpoint answers 404, THEN the run viewer shall show the Not found page with the ID, `No run has this ID on this server.` and a link Open Runs. (covers `B2.1`, `BTS-1.11`)
- **AC-44** IF the run endpoint answers `"chart": false`, THEN the run viewer shall show the header and the text of `B1-minimal-chart` AC-27, in the page's language, in place of the chart and the legend. (covers `B2.2`)
- **AC-58** IF the run has no trades, THEN the run viewer shall draw the chart with no trade markers and show the text of `B1-minimal-chart` AC-28 in the page's language. (covers `B2.2`)

### Public read-only access

- **AC-45** WHERE the target file sets `PUBLIC_HOST`, `./deploy.sh <target>` shall run a `proxy` service (Caddy) that publishes ports 80 and 443 on all interfaces, gets a Let's Encrypt certificate for `PUBLIC_HOST` and redirects HTTP to HTTPS (D-2). (covers `B2.1`, `BIZ-7.1`) *Changed after this spec was done, by `A0-skeleton` AC-44, AC-54 (D-1), 2026-12-25: the proxy is the shared project `proxy/`; its `deploy.sh` starts it and its target file sets `PUBLIC_HOST` and `PUBLIC_ACCESS`; `backtester`'s `deploy.sh` runs no proxy.*
- **AC-46** WHEN a `GET` or `HEAD` request reaches the proxy for `/api/v1/runs`, `/api/v1/runs/…`, `/api/v1/strategies`, `/api/v1/strategy-types`, a built UI file or any other path outside `/api/` and `/mcp`, FastAPI's `/docs` and `/openapi.json` included as public read-only pages (founder, 2026-12-11), the proxy shall pass it to `api` (D-2). (covers `B2.1`, `BTS-1.11`, `BTS-1.29`, `BTS-1.30`, `BIZ-7.3`) *Changed after this spec was done, by B6-open-access AC-1, AC-4 (D-1), 2026-12-14: holds only where `PUBLIC_ACCESS` is `read-only`, empty or absent; with `open` the proxy passes every request to `api`.* *Changed after this spec was done, by `A0-skeleton` AC-45, AC-46 (D-1), 2026-12-25: holds for requests for `PUBLIC_HOST`; the proxy passes every request for `CHAT_HOST` to `assistant` unchanged, except `/api/health`, which gets 404.*
- **AC-47** IF a request reaches the proxy with a method other than `GET` or `HEAD`, THEN the proxy shall answer 405 without passing it to `api` (D-2). (covers `B2.1`, `ARCH-5.2`) *Changed after this spec was done, by B6-open-access AC-1, AC-4 (D-1), 2026-12-14: holds only where `PUBLIC_ACCESS` is `read-only`, empty or absent; with `open` the proxy passes every request to `api`.* *Changed after this spec was done, by `A0-skeleton` AC-45, AC-46 (D-1), 2026-12-25: holds for requests for `PUBLIC_HOST`; the proxy passes every request for `CHAT_HOST` to `assistant` unchanged, except `/api/health`, which gets 404.*
- **AC-57** IF a request reaches the proxy for `/mcp`, `/mcp/…` or a path under `/api/` outside the list of AC-46, THEN the proxy shall answer 404 without passing it to `api` (D-2). (covers `B2.1`, `ARCH-5.2`) *Changed after this spec was done, by B6-open-access AC-1, AC-4 (D-1), 2026-12-14: holds only where `PUBLIC_ACCESS` is `read-only`, empty or absent; with `open` the proxy passes every request to `api`.* *Changed after this spec was done, by `A0-skeleton` AC-45, AC-46 (D-1), 2026-12-25: holds for requests for `PUBLIC_HOST`; the proxy passes every request for `CHAT_HOST` to `assistant` unchanged, except `/api/health`, which gets 404.*
- **AC-48** WHERE the target file does not set `PUBLIC_HOST`, `./deploy.sh <target>` shall run no `proxy` service and publish no port on an interface other than `127.0.0.1`. (covers `ARCH-6.10`)
- **AC-49** The file `deploy/targets/server.env.example` shall set `PUBLIC_HOST=<server-ip>.sslip.io` and `WEB_BASE_URL=https://<server-ip>.sslip.io` as placeholders, and the server bootstrap script shall allow 80 and 443 in ufw. (covers `B2.1`, `ARCH-6.2`)

### Deploy

- **AC-50** WHEN `./deploy.sh server` has exited 0, the link that `./bt.sh server run strategies/margin_zone_e50/eurusd_c.json --from 2022-02-02 --to 2022-04-29` prints shall open over HTTPS without the SSH tunnel, on a desktop browser and on a phone, showing the run's zones, levels, ZigZag with its final values, markers, stops and pending orders, and the legend, in English and with `?lang=ru` in Russian. (covers `B2.1`, `B2.2`, `B2.6`, `B2.12`, `ARCH-2.5`)
- **AC-51** WHEN `./deploy.sh server` has exited 0, the server's 5-year `strategies/sample_ma_cross/eurusd_m1.json` run (`B1-execution` AC-58) shall show its first chart within 3 s of opening its link, and a pan or zoom shall show the new range within 1 s **[P]**. (covers `B2.4`, `ARCH-2.5`)
- **AC-52** WHEN `./deploy.sh server` has exited 0, `POST https://<PUBLIC_HOST>/api/v1/runs` shall answer 405 and `GET https://<PUBLIC_HOST>/api/v1/health` and `/mcp` 404, from outside the server. (covers `B2.1`, `ARCH-5.2`)

### Fixes and controls (reopened 2026-12-11)

- **AC-73** WHEN the admin clicks anywhere in a History row, the Runs page shall open `/runs/<run_id>` in the same tab, and in a new tab for a Ctrl-click, a Cmd-click or a middle click. (covers `B2.2`, `BTS-1.31`)
- **AC-74** WHILE the pointer is over a History row, the Runs page shall show that row with a pointer cursor and the `surface-2` background. (covers `B2.2`)
- **AC-75** WHEN a History row has keyboard focus, reached with Tab, and the admin presses Enter, the Runs page shall open its run. (covers `B2.2`)
- **AC-76** WHEN the admin presses Hide all, the legend shall uncheck every row, trades, elements and panes included, so the chart shows only candles. (covers `B2.6`, `BTS-1.34`)
- **AC-77** WHILE every legend row is checked, the legend shall disable Show all. (covers `B2.6`)
- **AC-78** WHILE no legend row is checked, the legend shall disable Hide all. (covers `B2.6`)
- **AC-79** The price auto-scale shall fit the visible candles and every element's values where they are drawn in the visible range, edge values of AC-95 and AC-96 included, used and final, shown or hidden in the legend; trade stop loss and take profit lines and order lines are not elements and shall not count (D-6, founder, 2026-12-11). (covers `B2.2`, `B2.6`)
- **AC-80** WHEN a legend row is checked or unchecked, the chart shall keep its visible time range, each end within one chart bar, and its price scale. (covers `B2.6`, `BTS-1.34`)
- **AC-81** The chart header shall show `Zoom <f>×`, where `<f>` is the whole period's length divided by the visible span, with one decimal below 10 (`3.2×`) and as a whole number with a comma between thousands from 10 up (`1,234×`), the same in both languages (D-7, founder, 2026-12-11). (covers `B2.4`)
- **AC-82** WHEN the visible span changes by a wheel, a pinch, an axis drag or a header button, the chart header shall show the new zoom factor without waiting for a range to load. (covers `B2.4`)
- **AC-83** WHILE the price scale is in auto-scale, the chart header shall show `Price auto` and a disabled Auto button. (covers `B2.2`)
- **AC-84** WHILE the price scale is manual, the chart header shall show `Price <f>×`, where `<f>` is the auto-scale price range of the visible range divided by the visible price range, both spans including the scale margins so a scale just switched to manual reads `1.0×`, formatted as in AC-81, and an enabled Auto button. (covers `B2.2`)
- **AC-85** WHEN the admin presses Auto, Whole run, ‹ or ›, or double-clicks the price axis, the chart shall turn price auto-scale back on (D-6). (covers `B2.2`, `B2.4`)
- **AC-86** WHEN − or + is pressed while the price scale is manual, the chart shall keep the manual price scale. (covers `B2.4`)
- **AC-87** IF a drag on the price axis would make the factor of AC-84 lower than 0.25 or higher than 10, THEN the chart shall hold the factor at that limit (D-6). (covers `B2.2`)
- **AC-88** IF a vertical drag of the chart with a manual price scale would leave inside the price pane less of the visible bars' range, from their lowest low to their highest high, than the smaller of that range and 5 % of the pane's height, THEN the chart shall stop the drag at the last position where that much is inside (D-6); with no bars the drag is free (6.21). (covers `B2.2`)
- **AC-89** WHEN the run viewer opens or the browser reloads it, the chart shall show the whole period with the price scale in auto-scale. (covers `B2.2`, `B2.4`)
- **AC-90** WHILE the crosshair is on a chart bar holding a ● or ring of a shown `marker` element, the chart shall show a tooltip with one line per ● or ring: `<element name> · <value in the instrument's digits>` for a used value or `<element name> (final) · <value>` for a final one, followed by ` · <text>` when its text is not empty. (covers `B2.2`, `B1.34`, `BTS-1.33`) *Changed after this spec was done, by B6-crowded-markers AC-5, AC-7, 2026-12-12: trade lines come first in the same tooltip.*
- **AC-91** IF the crosshair's chart bar holds no ● or ring of a shown `marker` element, THEN the chart shall show no tooltip. (covers `B2.2`) *Changed after this spec was done, by B6-crowded-markers AC-8, 2026-12-12: a shown trade marker on the bar also shows the tooltip.*
- **AC-92** WHEN the chart loads a new range or changes its chart timeframe (AC-28), it shall keep the visible time range the admin set, each end within one bar of the new chart timeframe. (covers `B2.4`)
- **AC-93** WHEN the admin zooms with the mouse wheel or a pinch, the chart shall keep the time under the pointer or the pinch centre at the same horizontal position, within one bar of the chart timeframe after the zoom. (covers `B2.4`)
- **AC-94** WHEN the chart shows a range reached by any sequence of pans and zooms, it shall draw the same candles, trades, orders, elements and markers for it as when the run opens and the view is set to that range. (covers `B2.2`, `B2.4`, `BTS-1.32`)

- **AC-95** WHEN the chart endpoint answers, each `line`, `level` and `zone` element of AC-11 shall also hold `before` and `after`, each with `used` and `final` in the columns of AC-11 and at most one row: `before` the element's last value whose time (by AC-11) is before `from`, `after` its first value whose time is at or after `to`, a removed final value kept as null, and no row where there is none; `marker` elements shall hold neither (D-8). (covers `B2.4`, `BTS-1.32`, `BTS-1.33`)
- **AC-96** WHEN the chart draws a range, it shall draw each `line` element from its `before` value to its `after` value through its values in the range, cut at the first and the last loaded bar at the value interpolated in time there, and each `level` and `zone` from the first loaded bar with its `before` value until its next value, its last value holding to the last loaded bar (D-8). (covers `B2.2`, `B2.4`, `BTS-1.32`)

## 6. Edge cases

- 6.1 A run stored but not indexed (`B1-run-store` AC-29) → not listed; its link opens it (AC-26).
- 6.2 A run of a deleted or renamed config → listed under its old name with `config` null (AC-1; `B1-run-store` 6.7).
- 6.3 A type removed from the code with runs in the index → listed with `version` null; its runs open.
- 6.4 A range across a weekend or a data gap → fewer bars than the span allows; the timeframe still follows AC-9 by span.
- 6.5 A range outside the run's period → only the bars inside it, possibly none.
- 6.6 A DST change in the range → higher-timeframe bars follow the broker's server-time periods (AC-53); at a fall-back, an `M5`, `M15` or `M30` chart timeframe has one bar per open time for the repeated server hour, so these bars differ there from what `BarBuilder` builds (AC-53); the time axis follows the browser zone (`B1-minimal-chart` 6.6).
- 6.7 An element declared but never recorded → its legend row with nothing drawn (`B1-strategy-sdk` 6.5).
- 6.8 Several markers or values in one chart bar → markers all drawn on that bar; lines, levels and zones keep the last (AC-11). *Changed after this spec was done, by B6-crowded-markers AC-1, AC-3 (D-2), 2026-12-12: entries of one side merge into one marker with a count; exits keep a ● each with one label.*
- 6.9 A reversal, or an exit and entry in one bar → both markers on that bar (`B1-minimal-chart` 6.4). *Changed after this spec was done, by B6-crowded-markers 6.1, 2026-12-12: the tooltip lists both trades.*
- 6.10 A pending order with no end event → `B1-execution` AC-33 always writes one (`expired` or `cancelled` `end_of_run`).
- 6.11 A run of runs stored before `B1-execution` or `B1-run-store` → no orders, no initial stops, no equity panes (AC-5, AC-7, AC-36).
- 6.12 `?lang=de` → ignored; AC-17 goes on to the saved choice.
- 6.13 More than 5 elements → colours wrap from `element 1` (AC-33).
- 6.14 Let's Encrypt can't issue (port 80 blocked, sslip.io down) → Caddy keeps retrying and `./status.sh server` shows `proxy` unhealthy; the tunnel still works. *Changed after this spec was done, by `A0-skeleton` AC-50, AC-51 (D-1), 2026-12-25: `proxy/`'s `./status.sh server` shows the proxy unhealthy; `backtester`'s `status.sh` lists no proxy.*
- 6.15 A run stored before this spec → its `bars.parquet` and `elements.parquet` have pyarrow's default 1 M-row row groups, so its chart ranges are slower and use more memory until it is re-run; the 5-year run of AC-51 is re-run on the server before AC-51 is checked. New runs use 50,000-row groups.
- 6.16 A loaded range with no bars → a pan or zoom inside it loads nothing (no `[0, 0]` request); ‹, ›, −, + and Whole run still move the view and load its range.
- 6.17 A trade whose entry or exit is outside the loaded bars → its entry-to-exit line (keeping its slope) and its stop loss and take profit lines are clipped at the first or last loaded bar; a trade wholly outside them draws nothing.
- 6.18 A run's broker profile is not loaded → its chart opens at the lowest timeframe and a range that needs a higher one gets the error strip `Could not load chart: 503` (AC-72, AC-41).
- 6.19 A marker with an empty or null text → its tooltip line has the name and value only (AC-90).
- 6.20 Whole run → `Zoom 1.0×`; the view is never wider than the whole period (AC-65, AC-67), so the factor never drops below 1.
- 6.21 A manual price scale over a range with no bars → AC-88 has no range to keep and the drag is free; Auto, Whole run, ‹ or › bring the picture back (AC-85).
- 6.22 Hide all, then Show all → the panes come back with their data, with no request (AC-38).
- 6.23 An element far from the candles → auto-scale still includes it when it is hidden, so the candles stay squeezed until the admin stretches the price axis (D-6).
- 6.24 Several markers on one chart bar, used and final → one tooltip line each, in declaration order, used before final (AC-90).
- 6.25 An element with no value before the range → drawn from its first value in it; a `line` with no value after the range → it ends at its last value; a `level` or `zone` holds its last value to the last loaded bar either way (AC-96).
- 6.26 A `before` or `after` final value that is removed (null) → no edge point, so the final line has a break up to its first value in the range or after its last one (AC-34, AC-96).
- 6.27 A kept range end that falls inside a weekend or a data gap → it counts as kept when it lands on the bar on either side of the gap (AC-80, AC-92, AC-93; founder, 2026-12-11).
- 6.28 A wheel or pinch zoom-out that would go past the whole period → the chart shows the whole period (AC-67), and the time under the pointer may move: AC-67 overrides AC-93 at that limit (founder, 2026-12-11).
- 6.29 The densest views just before the chart timeframe steps up → candles narrower than a pixel, drawn as a band (D-9).
- 6.30 A wheel or pinch zoom where a chart bar is narrower than a pixel (D-9), or that changes the chart timeframe there → the time under the pointer is kept to within a pixel, not one bar: a pixel holds several bars, and the crosshair shows the nearest bar of the new timeframe (AC-93; measured 2026-12-12: about 5 h at the H4 to H1 step of a 258-day view; founder, 2026-12-12).

## 7. Non-functional requirements

- 7.1 Performance: AC-15, AC-51, AC-59. The run list and strategies endpoints answer within 1 s with 10,000 indexed runs **[P]** (`B1-run-store` 7.1).
- 7.2 Security: the public entry is read-only by method and by an allowlist of paths (AC-46, AC-47, AC-57), so an endpoint a later spec adds stays private until that spec opens it; FastAPI's `/docs` and `/openapi.json` are public, and a write tried from `/docs` gets the proxy's 405 (AC-46, AC-47); `api` mounts `runs` read-only and opens the run index read-only (AC-4, D-4); run IDs and query values are checked before any filesystem or SQL use (9.1).
- 7.3 Load on the terminal: none added. Public paths reach no endpoint that calls the bridge (AC-57).
- 7.4 Accessibility: every colour on the chart and legend pairs with a shape or word (`DESIGN.md`); legend checkboxes, chart buttons, Auto and History rows work from the keyboard with the 2 px focus outline; the zoom and price factors are text, not colour.
- 7.5 Observability: every new endpoint gets the request log line of `B0-deploy-skeleton` AC-24; the proxy logs each request as JSON.
- 7.6 Design: screens match the Runs and RunViewer artboards (`backtester/web/design/screens/`) for what this spec covers, checked with screenshots (skill `ui-design`). The chart controls of AC-81–AC-85 have no canvas round (founder, 2026-12-11): `Zoom <f>× · Price auto` (or `Price <f>×`) is muted 12 px text after the visible days, Auto is a ghost button before Whole run, and Auto and Whole run have 44 px targets on phones; `DESIGN.md` Known Gaps lists them.

## 8. Inputs (provenance)

- 8.1 Run folders: `record.json`, `trades.parquet`, `orders.parquet`, `equity.parquet`, `bars.parquet`, `elements.parquet` — [deterministic: the `runs` volume]
- 8.2 Run index and tiers — [deterministic: the SQLite `runs` table, `B1-run-store` AC-28, AC-37]
- 8.3 Strategy types and configs — [deterministic: the type registry and `strategies/` in the image]
- 8.4 Higher-timeframe chart bars — [deterministic: built from the run's stored bars and its broker profile]
- 8.5 Browser language, theme and time zone — [deterministic: the browser's `navigator.languages`, `prefers-color-scheme`, `Intl`]
- 8.6 UI design — [reused: `backtester/web/DESIGN.md`, the Runs and RunViewer artboards]
- 8.7 TLS certificate — [external: Let's Encrypt and sslip.io DNS, one issue per 60–90 days by Caddy] **[P]**
- 8.8 Russian interface texts — [deterministic: the dictionary in `web/`, written with the code]

## 9. Untrusted inputs

- 9.1 Path and query values from anyone on the internet (`run_id`, `type`, `strategy`, `limit`, `offset`, `from`, `to`, `lang`, the orders endpoint's `type`) → the run ID checked against the ULID pattern before any path (`B1-minimal-chart` AC-17), list filters bound as SQL parameters, numbers parsed as integers in range, `lang` only `en` or `ru`, an order `type` only one of AC-60; data, never instructions: never run, followed or shown unescaped.
- 9.2 Broker strings, element names, marker texts, order reasons and requester IDs in run files and the index → rendered as text by React, never as HTML; data, never instructions: never run, followed or shown unescaped.
- 9.3 HTTP methods and paths at the public entry → only the allowlist of AC-46 passes; data, never instructions: never run, followed or shown unescaped.

## 10. Decisions

- **D-1** **[P]** The chart loads by range, and the server picks the chart timeframe from the range's span: the run's lowest timeframe, or the lowest standard one above it that keeps the answer at 20,000 bars or fewer; higher-timeframe bars are built from the run's stored bars in broker server time, and line, level and zone values keep the last value per chart bar (founder, 2026-12-11). The UI loads one visible width either side of the view. This replaces `B1-minimal-chart` D-6 and settles `backtester/main-spec` 4.7.2. Why: a 5-year M1 run is about 1.8 M bars, too many for the browser and for the 300 MiB `api` budget, while 20,000 bars keep both light; one rule on the server keeps the UI free of sizing logic. Rejected: a manual timeframe switch with a zoom-out limit — the whole run could never be seen; whole-run loading up to a cap — 5-year M1 runs never open. *Changed after this spec was done, by B6-chart-jumps D-4, 2026-12-12: for the load of a jump only, the UI loads at least 4 days past the padded target.*
- **D-2** **[P]** On the server, a Caddy `proxy` service publishes 80 and 443 for `PUBLIC_HOST` (`<server-ip>.sslip.io` for now) with a Let's Encrypt certificate, and passes only `GET` and `HEAD` for an allowlist of paths: the UI, the run and strategy read endpoints and `strategy-types`. Every write, MCP, health and the `mt5` endpoints stay behind the SSH tunnel (founder, 2026-12-11). `WEB_BASE_URL` becomes `https://<PUBLIC_HOST>`. This changes ARCH-6.10 (published ports bind to `127.0.0.1` except the proxy's 80 and 443 where `PUBLIC_HOST` is set) and settles `backtester/main-spec` 6.7 and `B1-minimal-chart` D-5's open choice. Why: run links must open on phones and for traders (ARCH-5.4, BTS-1.43), the founder judges public read-only access low-risk, and an allowlist keeps the B3 live controls and B4 jobs private with no new decision. Rejected: Tailscale — traders' links would not open; the whole API public — anyone could start runs and load the terminal; a bought domain now — sslip.io needs none, and changing `PUBLIC_HOST` later needs no code. *Replaced in part by B6-open-access D-1, 2026-12-14: the allowlist applies where `PUBLIC_ACCESS` is `read-only`, empty or absent; `open` passes every request.* *Changed after this spec was done, by `A0-skeleton` AC-44, AC-54 (D-1), 2026-12-25: the proxy is the shared project `proxy/`; its `deploy.sh` starts it and its target file sets `PUBLIC_HOST` and `PUBLIC_ACCESS`; `backtester`'s `deploy.sh` runs no proxy.*
- **D-3** **[P]** The Runs page and `GET /api/v1/runs` read the SQLite run index, which `api` opens read-only (D-4); strategies come from the registry, the configs in the image and the index. Why: the index exists to find runs (`B1-run-store` D-1) and counts tiers as `bt tiers` does; scanning every `record.json` would grow with the runs. Rejected: listing run folders — slow at thousands of runs and no tier counts.

- **D-4** `api` mounts the `db` volume read-write and opens the run index only as a read-only SQLite connection (`file:<path>?mode=ro`), so any write fails in SQLite itself (founder, 2026-12-11). Why: the index is in WAL mode, and SQLite refuses `mode=ro` on a database in a read-only folder (`attempt to write a readonly database`, reproduced 2026-12-11), as the `backup` service already found; read-only data stays enforced, by the connection instead of the mount. Rejected: a read-only mount with `immutable=1` — it skips locking and the WAL, so `api` would miss or misread rows while `bt run` or `refdata` writes; leaving WAL mode — `bt run` and `refdata` write at the same time and need it. *Replaced by B2-run-panels D-5, 2026-12-12, for deleting a run only.*
- **D-5** **[P]** The orders endpoint answers columns, encoded one column at a time with times as integer Unix seconds as the chart's (`B1-minimal-chart` D-3), and takes an optional repeatable `type` filter; the chart asks only for `limit` and `stop` (founder, 2026-12-11). Why: the 5-year `sample_ma_cross/eurusd_m1` run stores 166,874 order rows and none of them `limit` or `stop`; as one object per row that is 40 MB of JSON and a 326 MiB peak before validation (measured 2026-12-11), over the 300 MiB `api` budget and the 3 s of AC-51, all for rows the chart doesn't draw. Rejected: pending-order lines inside the chart's range answer — mixes two resources, and the Orders tab (`B2-run-panels`) still needs the raw rows; paging only — the chart would loop over pages and the whole list stays costly; a larger budget — longer or busier runs break it again.
- **D-6** Price auto-scale fits the candles and every element in the visible range, shown or hidden, so a legend toggle never moves the view. A price-axis drag makes the scale manual, held between 0.25× and 10× of the auto range and never dragged off the visible candles; Auto, Whole run, ‹, › and a double-click on the axis turn auto-scale back on, while − and + keep the manual scale (founder, 2026-12-11). Why: the founder reported toggles shifting the view and a lost picture with only a hidden double-click to recover; ‹ and › jump to a trade that a stale manual scale would often miss. Rejected: refitting to the shown items, as TradingView does — every toggle shifts the vertical zoom; turning auto-scale on by itself once the candles leave the pane — drops the admin's stretch without asking; no manual price scale at all — narrow zones can't be read.
- **D-7** The zoom factor is the whole period's length over the visible span, so Whole run is 1× (founder, 2026-12-11). Why: one number that reads the same on any run and matches Whole run as the widest view (AC-65). Rejected: the visible span as a duration — not asked for; a factor relative to the previous view — meaningless after a pan.

- **D-8** **[P]** The chart answer carries, per `line`, `level` and `zone` element, its last used and final value before the range and its first after it, and the UI draws each element from the first loaded bar to the last: interpolated for `line`, held for `level` and `zone`; markers are point events and carry nothing (founder, 2026-12-11). Why: values are recorded sparsely (once per H4 bar, or once per ZigZag pivot), so at a close zoom the range holds one value or none and the element vanishes; the drawing must depend only on the range, not on the zoom path (AC-94). Rejected: keeping values from earlier loads in the UI — what is drawn would depend on the path of pans and zooms, and a run opened at a close range would still miss them; loading a wider range — a ZigZag pivot can be weeks away, past the 20,000-bar limit of D-1.
- **D-9** The chart lets bars be narrower than a pixel (Lightweight Charts `timeScale.minBarSpacing` 0.03 px), so every view the AC-9 rule allows (about 6,667 bars: 20,000 over the view ± 1 width) fits from 360 px wide up and is shown exactly as asked (founder, 2026-12-12). Why: the library's default of 0.5 px silently cut any wider view to about 2,143 bars on a 1138 px desktop chart, keeping the right end, so a whole-period open started weeks late (AC-27, AC-89), reloads moved the view (AC-92) and wheel zoom-out stuck below the next timeframe; measured as the second cause of R0.1 on 2026-12-12. Rejected: the server picking the chart timeframe from the chart's pixel width — needs a new API input and changes AC-9 and D-1. Cost, accepted: just before the timeframe steps up, the densest views draw candles thinner than a pixel, as a band (6.29).
- **D-10** The price axis keeps the widest width it has been drawn at during a visit: a longer label widens it, a shorter one never narrows it (Lightweight Charts `rightPriceScale.minimumWidth`) (founder, 2026-12-12). Why: a resize keeps the visible time range (AC-92), so an axis that narrows when a range load shortens a label spreads the same range over a wider plot and moves the bars under a still pointer (1.11); measured 2026-12-12: 80 to 72 px at a 54-day view moved the pointer's bar by 3 hours, against the one bar of AC-93. Rejected: keeping the bar width on a resize — the plot still slides by the same pixels, from the other side; keeping the time under the pointer on every resize — more code, and helps only while the pointer is on the chart. Cost, accepted: after labels get shorter, the axis keeps a few pixels of empty space until the page is reloaded.

## 11. Open questions

_None._
