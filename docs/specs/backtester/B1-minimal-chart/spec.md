# B1: Minimal chart: a run opens from its link with price, trades and lines

- Status: done
- Stage: `B2.7`, `B2.11` — Done when: "every run opens on the server from its link, on desktop and phone, with its chart, toggleable chart elements, tables and stats; the data view shows coverage and gaps."
- Supersedes: —
- Changed later: B1-strategy-sdk (2026-12-08, after this spec was done): AC-2, AC-4, D-2
- Changed later: B2-run-viewer (2026-12-11, after this spec was done): AC-11, AC-13, AC-14, AC-15, AC-30, AC-31, AC-32, AC-33, D-5, D-6
- Changed later: B6-crowded-markers (2026-12-12, after this spec was done): AC-25, 6.4
- Changed later: B3-live-view (2026-12-14, after this spec was done): AC-12

## 1. Problem and motivation

- 1.1 `bt run` stores a run and prints its numbers (`B1-walking-skeleton`), but the admin (the founder) can't see what the strategy did on the chart. The web UI is the main way to use `backtester` (BTS-1.29), and nothing serves it yet.
- 1.2 `backtester/main-spec` D-3 puts a minimal run chart right after the walking skeleton. Problems with UI serving (SPA build, routing beside the API and MCP, volumes, the tunnel) then show up early, and the design can start from a real chart (`backtester/main-spec` 8.3.1).
- 1.3 Showing a chart raises two problems. A run doesn't keep its bars, and the price cache can't rebuild a run that reaches into an unfinished cache period (`B1-walking-skeleton` D-7). The UI may not compute indicator values itself (`backtester/main-spec` 2.9), so a strategy needs a way to record them (D-1, D-2).

## 2. Goals

- 2.1 `bt run` prints the run's link (B2.7).
- 2.2 Read endpoints for one run: its record and metrics, its trades and its chart data, under `/api/v1/runs/{run_id}`. The web UI reads runs only through them (B2.11, ARCH-4.7).
- 2.3 The `api` service serves a React SPA. `/runs/:runId` shows the run's candlesticks, entry and exit markers, and the strategy's recorded lines, with times in the browser's time zone.
- 2.4 Each new run also stores its bars and its recorded values. `sample_ma_cross` records its two moving averages (D-1, D-2).
- 2.5 This starts B2.1 (a run opens from its link) and B2.2 (price chart with entries, exits and elements). `B2-run-viewer` finishes them (`backtester/main-spec` 1.2).
- 2.6 Deployed: on the server, a link printed by `./bt.sh server run …` opens the run's chart through the SSH tunnel (AC-34).

## 3. Non-goals

- 3.1 `B2.1`, `B2.2`, `B2.4`, `B2.6` — this spec only starts B2.1 and B2.2. Picking a strategy type and then a run (BTS-1.31), every element kind, pending orders, the legend and loading by time range for long runs belong to `B2-run-viewer`. Until then the chart loads a whole run, up to the cap of AC-14.
- 3.2 `B2.5`, `B2.8`, `B2.9`, `B2.10` — the stats panel (so no metrics on the page), the trades, orders and signals tables, the data view and the phone layout belong to `B2-run-panels`.
- 3.3 `B1.34`, `B1.35` — elements a strategy type declares, element kinds other than a line, and used versus final values belong to `B1-strategy-sdk`, which replaces the `record` call of AC-2 (D-2).
- 3.4 Access over Tailscale or from the internet, phone access and links for others — decided by `B2-run-viewer`, as `B0-deploy-skeleton` 3.5 and D-3 and ARCH-6.10 leave it to the B2 spec. Until then the server is reached through the SSH tunnel (D-5).
- 3.5 The design (`backtester/web/DESIGN.md`, the Design artifact, a dark theme) — the design activity after this block (`backtester/main-spec` 8.3). Until then the UI uses shadcn's default light theme.
- 3.6 Chart data for runs stored before this spec — not backfilled; their page says so (AC-27).
- 3.7 MCP tools for runs (B4.13) and a frozen, versioned API contract (B4.15) — `B4-mcp` and `B4-api`. `B4-api` may still reshape the endpoints of this spec (D-4).
- 3.8 Later: tooltips on markers, a metrics row on the run page, a list of recent runs on `/`.

## 4. User stories

- 4.1 As the admin, I run `./bt.sh server run strategies/sample_ma_cross/eurusd_h1.json --from 2025-01-01 --to 2025-12-31`, open the printed link in my browser through the SSH tunnel, and see EURUSD H1 candles with the two moving averages and a marker at every entry and exit, in my laptop's time zone.

## 5. Acceptance criteria

### Run folder and recorded values

- **AC-1** WHEN a run finishes, `bt run` shall also write `bars.parquet` to the run folder. It holds every bar the run ran on, oldest first, with its open time (UTC), open, high, low, close, tick volume and spread, and those bars give the SHA-256 that `record.json` holds in `bars.sha256` (D-1). (covers `ARCH-7.3`)
- **AC-2** The strategy context shall offer `record(name, value)`, which stores `value` as the value of the line `name` at the current bar (D-2). (covers `ARCH-7.3`) *Changed after this spec was done, by B1-strategy-sdk AC-34, AC-36 (D-10, D-11), 2026-12-08: `record` stores the used value of a declared element of any kind at the current step, and `revise` sets final values.*
- **AC-3** IF a strategy records a value that is not a finite number, or records the same name twice on one bar, THEN `bt run` shall exit 1 with the text of `B1-walking-skeleton` AC-8 and write no run folder. (covers `ARCH-7.3`)
- **AC-4** WHEN a run finishes, `bt run` shall write `elements.parquet` to the run folder. It has one row per recorded value, with the name, the bar's open time (UTC) and the value, sorted by name, then time. (covers `ARCH-7.3`) *Changed after this spec was done, by B1-strategy-sdk AC-38 (D-11), 2026-12-08: rows are keyed by step time and carry the kind, the view (`used` or `final`) and the columns `value`, `low`, `high` and `text`.*
- **AC-5** WHEN `sample_ma_cross` computes its averages on a bar, it shall record the fast average as `SMA <fast>` and the slow one as `SMA <slow>`. These are the values it compares for the cross, recorded from the first bar each average is defined on. (covers `ARCH-7.3`)
- **AC-6** WHEN the same config, period and seed run twice on the same cached bars, the two runs' `bars.parquet` and `elements.parquet` shall be byte-identical. (covers `ARCH-7.4`)

### Run link

- **AC-7** WHERE `WEB_BASE_URL` is set, WHEN a run finishes, `bt run` shall print `link: <WEB_BASE_URL>/runs/<run_id>`, with any trailing `/` of the base removed, as the last line of its summary. (covers `B2.7`, `ARCH-5.4`)
- **AC-8** WHERE `WEB_BASE_URL` is not set, WHEN a run finishes, `bt run` shall print `WEB_BASE_URL not set; no run link` to stderr instead of the link line. (covers `B2.7`)
- **AC-9** IF `WEB_BASE_URL` does not start with `http://` or `https://`, or holds whitespace or a control character, THEN `bt run` shall exit 1 with `bad WEB_BASE_URL: <value>` before any bridge request. (covers `B2.7`)
- **AC-10** IF the target file has no `WEB_BASE_URL`, THEN `./bt.sh <target> run …` shall exit non-zero and print `WEB_BASE_URL is missing or empty`. (covers `B2.7`, `ARCH-6.2`)
- **AC-11** The files `deploy/targets/local.env.example` and `server.env.example` shall set `WEB_BASE_URL=http://localhost:8000`. (covers `B2.7`, `ARCH-6.2`) *Changed after this spec was done, by B2-run-viewer AC-49 (D-2), 2026-12-11: `server.env.example` sets `PUBLIC_HOST` and `WEB_BASE_URL=https://<PUBLIC_HOST>`.*

### Read endpoints

- **AC-12** WHEN `GET /api/v1/runs/{run_id}` names a stored run, the API shall answer 200 with `{"record": …, "metrics": …, "chart": <bool>}`: the run's `record.json` and `metrics.json` as stored, and whether its folder holds `bars.parquet`. (covers `B2.11`, `ARCH-4.7`) *Changed after this spec was done, by B3-live-view AC-17, AC-28 (D-4), 2026-12-14: the answer also always holds `position` and `terminal_off_since`, null for a run that is not `running`.*
- **AC-13** WHEN `GET /api/v1/runs/{run_id}/trades` names a stored run, the API shall answer 200 with `{"trades": [...]}`. There is one object per row of `trades.parquet`, in file order, with the keys of `B1-walking-skeleton` AC-36 and its times as `YYYY-MM-DDTHH:MM:SSZ`. (covers `B2.11`, `ARCH-4.7`) *Changed after this spec was done, by B2-run-viewer AC-5, 2026-12-11: every stored exit reason is answered, and each trade adds `initial_sl` and `initial_tp`.*
- **AC-14** WHEN `GET /api/v1/runs/{run_id}/chart` names a stored run with `bars.parquet` and at most 200,000 bars **[P]**, the API shall answer 200 with `{"bars": {"time": [...], "open": [...], "high": [...], "low": [...], "close": [...]}, "elements": [{"name": …, "time": [...], "value": [...]}]}`. Times are integer Unix seconds (UTC), elements are sorted by name, and a run without `elements.parquet` gets an empty list (D-3, D-6). (covers `B2.11`, `ARCH-4.7`) *Changed after this spec was done, by B2-run-viewer AC-9–AC-14 (D-1), 2026-12-11: the chart endpoint takes `from` and `to`, picks the chart timeframe, answers at most 20,000 bars and every element kind with used and final values.*
- **AC-15** IF a run has more than 200,000 bars, THEN `GET /api/v1/runs/{run_id}/chart` shall answer 422 with `run has <n> bars; charts above 200,000 bars come with range loading` (D-6). (covers `B2.11`) *Changed after this spec was done, by B2-run-viewer AC-13 (D-1), 2026-12-11: there is no bar cap; only a range too long even for D1 answers 422.*
- **AC-16** IF a stored run has no `bars.parquet`, THEN `GET /api/v1/runs/{run_id}/chart` shall answer 404 with `no chart data for run <run_id>`. (covers `B2.11`)
- **AC-17** IF `{run_id}` is not 26 characters of Crockford base32 in upper case, or no folder `runs/<run_id>/` exists, THEN each endpoint of AC-12–AC-14 shall answer 404 with `run not found: <run_id>`, and a malformed ID shall reach no filesystem call. (covers `B2.11`)
- **AC-18** WHILE the bridge or the terminal is down, the endpoints of AC-12–AC-14 shall answer as they do when it is up. (covers `ARCH-3.6`)
- **AC-19** The `api` service shall mount the `runs` volume read-only, at the path `bt run` writes runs to. (covers `ARCH-6.6`)

### Serving the UI

- **AC-20** WHEN a browser requests a path outside `/api/` and `/mcp` that is not a built UI file, the `api` service shall answer 200 with the SPA's `index.html`. (covers `B2.11`)
- **AC-21** IF a path under `/api/` matches no endpoint, THEN the `api` service shall answer a JSON 404, never `index.html`. (covers `B2.11`)
- **AC-22** The web UI shall read run data only through the endpoints of AC-12–AC-14. (covers `B2.11`, `ARCH-4.7`)

### The run page `/runs/:runId`

- **AC-23** WHEN `/runs/<run_id>` opens for a stored run, the run viewer shall show a header with the strategy type and version, the symbol, the timeframe, `Times in <IANA zone of the browser>`, and the period twice: as `<from> 00:00 server – <to + 1 day> 00:00 server`, and as the same bounds in local time in the format `YYYY-MM-DD HH:MM ±HH:MM`, each with the offset valid at that time (`B1-walking-skeleton` D-1, D-2). (covers `ARCH-5.4`, `ARCH-7.6`)
- **AC-24** WHEN a run's chart data has loaded, the run viewer shall draw its bars as candlesticks, with the time axis and the crosshair in the browser's time zone. (covers `ARCH-5.4`, `ARCH-7.6`)
- **AC-25** WHEN a run's chart data and trades have loaded, the run viewer shall draw an entry marker on each trade's entry bar (▲ below the bar for a long, ▼ above the bar for a short) and a ● exit marker on its exit bar. (covers `ARCH-5.4`) *Changed after this spec was done, by B6-crowded-markers AC-1–AC-3 (D-2), 2026-12-12: two or more entries of one side on a chart bar draw one marker with a count; on a bar with several exits only the last carries a label, `exit ×<n>`.*
- **AC-26** WHEN a run's chart data has loaded, the run viewer shall draw each element as a line on the price chart, labelled with its name on the price axis. (covers `ARCH-5.4`)
- **AC-27** IF the run endpoint answers `"chart": false`, THEN the run viewer shall show the header and `This run was stored before charts; run it again to chart it.` in place of the chart. (covers `ARCH-5.4`)
- **AC-28** IF the run has no trades, THEN the run viewer shall draw the chart with no markers and show `No trades in this run.` (covers `ARCH-5.4`)
- **AC-29** IF the chart endpoint answers 422, THEN the run viewer shall show the header and the answer's text in place of the chart. (covers `ARCH-5.4`)
- **AC-30** IF the run endpoint answers 404, THEN the run viewer shall show `Run <run_id> not found.` (covers `ARCH-5.4`) *Changed after this spec was done, by B2-run-viewer AC-42, AC-43, 2026-12-11: a malformed or unknown run ID opens the Not found page.*
- **AC-31** IF an endpoint gives no answer or answers 5xx, THEN the run viewer shall show `Could not load run <run_id>: <HTTP status or "no answer">` with a Retry button that repeats the failed requests **[P]**. (covers `ARCH-5.4`) *Changed after this spec was done, by B2-run-viewer AC-41, 2026-12-11: the error strip reads `Could not load <what>: …` and keeps the page layout.*
- **AC-32** WHILE the run or its chart data is loading, the run viewer shall show `Loading run <run_id>…` **[P]**. (covers `ARCH-5.4`) *Changed after this spec was done, by B2-run-viewer AC-40, 2026-12-11: skeletons replace the loading text.*
- **AC-33** WHEN `/` opens, the web UI shall show `Open a run from its link; bt run prints it.`, and on any other path that matches no route it shall show `Page not found.` (covers `B2.11`) *Changed after this spec was done, by B2-run-viewer AC-22, 2026-12-11: `/` opens the Runs page.*

### Deploy

- **AC-34** WHEN `./deploy.sh server` has exited 0 and `./bt.sh server run strategies/sample_ma_cross/eurusd_h1.json --from 2025-01-01 --to 2025-12-31` has printed its link, opening that link through the SSH tunnel shall show the run's candlesticks, its entry and exit markers and the lines `SMA 10` and `SMA 30`. (covers `B2.7`, `ARCH-2.5`)

## 6. Edge cases

- 6.1 Bars before an average is defined → no value is recorded there, so its line starts later (AC-5).
- 6.2 A run in progress, or its `.partial/` staging folder → no run folder yet, or not a run ID, so 404 (AC-17). A run that finishes while `api` runs is readable at once, because its folder appears whole (`B1-walking-skeleton` AC-38).
- 6.3 Weekends, holidays and other holes in the bars → the chart's time axis skips them, as Lightweight Charts does for missing times. Gaps are shown by `B2-run-panels` (B2.9).
- 6.4 A reversal: one trade exits and the next enters on the same bar → both markers on that bar. *Changed after this spec was done, by B6-crowded-markers 6.1, 2026-12-12: the tooltip lists both trades.*
- 6.5 A trade closed with `end_of_run` → its exit marker sits on the last bar.
- 6.6 The browser's zone has DST → the header's local bounds can show two offsets (AC-23); the axis follows the zone.
- 6.7 The browser reports no time zone → it shows UTC and `Times in UTC`.
- 6.8 A run ID in lower case → 404 (AC-17); `bt run` always prints the canonical upper-case ULID.
- 6.9 A run of one bar → one candle, no lines for `sample_ma_cross` (6.1), no trades (AC-28).
- 6.10 The local stack and the server tunnel both on local port 8000 → the tunnel fails to bind. The admin stops one or tunnels to another local port and sets that port in the server's `WEB_BASE_URL`.

## 7. Non-functional requirements

- 7.1 Performance **[P]**: a one-year H1 run (about 6,200 bars) opens in under 2 s on `local`. The chart response is gzip-compressed when the client accepts it.
- 7.2 Memory: `api` stays within its 300 MiB budget (`B0-deploy-skeleton` 7.5) when it serves a chart at the 200,000-bar cap.
- 7.3 Security: no endpoint writes; `api` mounts `runs` read-only (AC-19); a run ID is checked before it reaches a path (AC-17); published ports stay bound to `127.0.0.1` (`B0-deploy-skeleton` AC-23).
- 7.4 Load on the terminal: none added. The UI reads only run files, and `bt run` makes the same bridge requests as before.
- 7.5 Build: the app image holds the built UI and no Node runtime (skill `react-spa`, Serving and deploy); `./check.sh` also runs the UI's checks.
- 7.6 Observability: every new endpoint and UI path gets the request log line of `B0-deploy-skeleton` AC-24.

## 8. Inputs (provenance)

- 8.1 Run folders: `record.json`, `metrics.json`, `trades.parquet`, `bars.parquet`, `elements.parquet` — [deterministic: the `runs` volume]
- 8.2 The bars a run ran on — [reused: `B1-walking-skeleton` `run_backtest`, from the price cache and the bridge as before]
- 8.3 Recorded line values — [deterministic: computed by the strategy from the run's bars]
- 8.4 `WEB_BASE_URL` — [deterministic: `deploy/targets/<target>.env`]
- 8.5 The browser's time zone — [deterministic: the browser's `Intl` settings]
- 8.6 UI stack: React, Vite, TanStack Query, shadcn, Lightweight Charts — [reused: skill `react-spa`]

## 9. Untrusted inputs

- 9.1 `{run_id}` in API and UI paths, from anyone on the tunnel → checked against the ULID pattern before any filesystem call (AC-17); data, never instructions: never run, followed or shown unescaped.
- 9.2 `WEB_BASE_URL` → checked for scheme, whitespace and control characters (AC-9); data, never instructions: never run, followed or shown unescaped.
- 9.3 Broker strings stored in run files (account server, symbol, profit currency) and element names → rendered as text by React, never as HTML; data, never instructions: never run, followed or shown unescaped.

## 10. Decisions

- **D-1** **[P]** Each run stores the bars it ran on in `bars.parquet` until data snapshots exist (B1.6); `B1-run-store` then decides whether a run points to a snapshot instead (`backtester/main-spec` 4.3.3). Why: the cache never keeps an unfinished period (`B1-walking-skeleton` D-7), so it can't rebuild a run that reaches the current month or year, and a run folder with its own bars needs nothing else to chart. Rejected: reading the run's bars from the cache — fails for runs that touch an unfinished period; fetching them from MT5 — loads the one terminal for a page view (ARCH-3.1).
- **D-2** **[P]** A strategy records lines with one context call, `record(name, value)`, stored in `elements.parquet`; `B1-strategy-sdk` replaces it with chart elements the type declares, with used and final values (B1.34, B1.35). Why: the UI never computes values (`backtester/main-spec` 2.9), and a recorded line tests the path from strategy to chart before the full element model exists. Rejected: no lines yet — the design would start without any element; the UI computing the averages — breaks 2.9. *Replaced by B1-strategy-sdk D-11, 2026-12-08.*
- **D-3** **[P]** The chart endpoint sends its series as columns, with times as integer Unix seconds; every other API time is an ISO 8601 UTC string. Why: columns with integers are several times smaller than one object per bar for 200,000 bars, and Lightweight Charts takes UTC seconds (skill `react-spa` rule 8). Rejected: one object per bar with ISO times — about three times larger.
- **D-4** **[P]** The endpoints of AC-12–AC-14 are the start of the B4 API (B2.11); `B4-api` may reshape them until the versioned contract of B4.15. Why: the UI needs them now, and the contract is frozen only once `agents` depends on it. Rejected: a private UI-only API — breaks ARCH-4.7.
- **D-5** **[P]** The run link's base comes from `WEB_BASE_URL` in the target file, `http://localhost:8000` on both targets for now, with the server reached through the SSH tunnel (`B0-deploy-skeleton` D-3). `B2-run-viewer` decides Tailscale or public access and then changes only this value. Why: one admin on a desktop needs nothing more yet, and a later domain needs no code change. Rejected: building the base from `API_PORT` — wrong behind a tunnel or a domain; deciding public access now — no user needs it before phone links. *Changed after this spec was done, by B2-run-viewer D-2, 2026-12-11: the server's run links use `https://<PUBLIC_HOST>` through a public read-only proxy; the tunnel stays for writes and MCP.*
- **D-6** **[P]** The chart endpoint refuses runs over 200,000 bars until range loading (B2.4). Why: a whole-run answer above that strains the `api` memory budget and the browser. Rejected: no cap — one long M1 run can stop `api`. *Replaced by B2-run-viewer D-1, 2026-12-11.*

## 11. Open questions

_None._
