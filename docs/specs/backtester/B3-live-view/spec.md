# B3: Live view: live and signal runs update on their own in the run viewer and on Runs

- Status: done
- Stage: `B3.9` — Done when: "a strategy started from the UI trades on demo for a week unattended and its live view matches its log; a signal run's signals for that week match a backtest over the same week."
- Supersedes: —
- Changed later: B3-live-launcher (2026-12-14, after this spec was done): AC-10, AC-13, AC-21
- Changed later: B1-independent-positions (2026-12-17, after this spec was done): AC-17, AC-18, AC-19, AC-21

## 1. Problem and motivation

- 1.1 A live or signal run already opens from its link and shows its bars, orders and trades as of the request (`B3-live-runner` AC-43). But the page is a snapshot: the admin reloads it to see a new bar, fill or log row, and the header calls the run `✓ Completed` with a `Backtest ·` meta line (`B2-run-viewer` AC-26). There is no sign of whether the run is live, cut off from MT5 or ended (BTS-1.37).
- 1.2 The stage's "Done when" checks a week of unattended trading against the run's log. The admin needs to see the run as it trades, open position included, without reloading, on desktop and phone (B3.9, BTS-1.12).
- 1.3 The Runs page lists every run in one History table with no kind or status, so the running runs cannot be told apart and found (`B2-run-viewer` 3.4).
- 1.4 Starting and stopping from the UI, the Launch page's Live and Signal, the summary's `since` and MCP read tools come in `B3-live-launcher` (founder, 2026-12-14: split of `backtester/main-spec` row 31).

## 2. Goals

- 2.1 An open live or signal run shows each new bar, element, marker, order, trade, signal, log row and stat within 5 s of the run storing it, with no reload, as a reload would show it.
- 2.2 The header tells live, signal, reconnecting, terminal off, stopped and failed apart.
- 2.3 The key stats show the open position and its floating P&L, and how long the run has run.
- 2.4 The Runs page shows running runs in a Live now block that updates on its own, and History tells runs apart by kind and status.

## 3. Non-goals

- 3.1 `B3.4`, `B3.11`, `BTS-1.39`, `ARCH-5.2` — starting and stopping from the UI and the API, the Stop… button and its dialog (in the viewer and on Live now rows), Live and Signal on Launch, the summary's `since`, MCP read tools for live runs, and whether `PUBLIC_ACCESS=open` exposes live controls: `B3-live-launcher`. The watching half of `BTS-1.12` is this spec's.
- 3.2 `B3.10` — the drift check: `B3-drift-check`.
- 3.3 The Demo account equity pane of the design — Later (founder, 2026-12-14): it is the whole account across runs, and nothing stores it (D-3).
- 3.4 The open position's floating P&L in the Equity curve, and an `open · unrealised` row in the Trades table — Later; the key stats show it (D-3).
- 3.5 A forming candle from ticks — the chart shows closed M1 bars only, the bars the strategy decides on; ticks would load the single terminal (ARCH-3.6).
- 3.6 Running backtest jobs — their page already updates (`B4-launcher`).
- 3.7 Sounds, browser notifications and alerts — `agents` sends alerts (`B3-live-events` D-1).
- 3.8 A canvas round — this spec drops one pane and adds one label to the approved design; `implement` records both in `DESIGN.md` (D-3).

## 4. User stories

- 4.1 As the admin, I leave a live run open on my laptop; when an H4 signal fills, its marker, the Orders row, the Log row and the Open P&L appear within seconds, while the chart keeps the newest bar in view.
- 4.2 As the admin, I open the Runs page on Monday and see in Live now which runs are running, with their net and open P&L, and open one.
- 4.3 As the admin, I open a live run on my phone during a deploy; it shows Reconnecting, then catches up with what it missed.

## 5. Acceptance criteria

### Updates (B3.9, D-1)

- **AC-1** WHILE a live or signal run is `running`, WHEN the run stores a new bar of its lowest timeframe, chart element value, order event, trade, signal or log row, the open run viewer shall show within 5 s **[P]**, with no reload, the chart bars, chart elements, markers, Equity and Drawdown panes, key stats, tab counts and the rows of each table's current page that a reload of the page at that moment would show for the same view, page and order. (covers `B3.9`, `BTS-1.37`, `BTS-1.12`)
- **AC-2** WHEN the run viewer shows an update of AC-1, it shall show no bar, marker or table row twice, and shall keep the selected table row selected and highlighted. (covers `B3.9`, `BTS-1.37`)
- **AC-3** WHILE a table shows a page other than its first, or shows oldest first, WHEN the run stores a row of that table, the run viewer shall keep the rows on screen and update only the table's total, range text and tab count. (covers `B3.9`)
- **AC-4** WHEN a live or signal run opens in the run viewer, its Trades, Orders, Signals and Log tables shall show newest first; the Trades, Orders and Signals flip of `B6-table-navigation` AC-8–AC-10 still applies (D-5). (covers `B3.9`, `BTS-1.37`)
- **AC-5** WHILE the run viewer's visible range includes the run's newest bar, WHEN a new bar arrives, the chart shall move its view so the newest bar stays in view at the same visible span. (covers `B3.9`, `BTS-1.37`)
- **AC-6** WHILE the visible range does not include the run's newest bar, the chart header shall show a `Follow latest` button and new bars shall not move the view; WHEN the admin presses it, the chart shall show the newest bar at the right edge at the same visible span and hide the button. (covers `B3.9`)
- **AC-7** WHILE the page's browser tab is hidden, the run viewer shall make no request for updates; WHEN the tab is shown again, it shall show within 5 s **[P]** what AC-1 says a reload would. (covers `B3.9`)
- **AC-8** WHERE a run's `mode` is `backtest` or its `status` is not `running`, the run viewer shall open no update stream and make no request after the page has loaded, except on the admin's own actions. (covers `B3.9`)

### Header and states (B3.9, BTS-1.37)

- **AC-9** WHEN `/runs/<run_id>` opens a live or signal run, the run viewer shall show the title of `B2-run-viewer` AC-26 with the run's status in place of `✓ Completed`, and the meta line of AC-26 with `Live · ` or `Signal · ` in place of `Backtest · ` and `Started <start, local>` in place of the period. (covers `B3.9`, `BTS-1.12`)
- **AC-10** WHILE a live run is `running` and the page receives updates, the status shall read `● Live · updated <HH:MM:SS>`, and `● Signal · updated <HH:MM:SS>` for a signal run, with the browser's local time of the last update the page received (of the page load before the first). (covers `B3.9`, `BTS-1.37`) *Changed after this spec was done, by B3-live-launcher AC-33 (D-5), 2026-12-14: while the run has a stop request, the status reads `◌ Stopping…` instead.*
- **AC-11** IF the page cannot reach the server, THEN the status shall read `⚠ Reconnecting` within 10 s **[P]**, the page shall keep everything it shows, and it shall try again until it reaches the server. (covers `B3.9`)
- **AC-12** WHEN the page reaches the server again after `⚠ Reconnecting`, the run viewer shall show within 5 s **[P]** what AC-1 says a reload would, with nothing shown twice (AC-2), and the status of AC-10 or AC-14. (covers `B3.9`)
- **AC-13** WHILE the run's log holds a terminal-lost row of `B3-live-events` AC-10 with no back row of its AC-11 and no start or resume row of its AC-8 after it, the status shall read `⚠ Terminal off · since <HH:MM>`, with the local time of that row, in place of AC-10's. (covers `B3.9`, `BTS-1.37`) *Changed after this spec was done, by B3-live-launcher AC-33 (D-5), 2026-12-14: while the run has a stop request, the status reads `◌ Stopping…` instead.*
- **AC-14** WHEN a run the page shows as `running` ends, the run viewer shall show within 5 s **[P]**, with no reload, `■ Stopped` or `✕ Failed` as its status, its final bars, stats and tables, and no Follow latest button or `updated` time. (covers `B3.9`)
- **AC-15** WHILE the run viewer shows a live or signal run whose `status` is `failed`, it shall show under the meta line an error strip `✕ Failed: <error>` with the run's error, above the chart, stats and tables. (covers `B3.9`)
- **AC-16** WHILE the viewport is narrower than 768 px, the run viewer shall show the status of AC-10–AC-14 beside the title, the Follow latest button in the chart header, and the updates of AC-1, as on desktop (`B2-run-panels` AC-35, AC-38). (covers `B3.9`, `BTS-1.43`)

### Key stats and the open position (B3.9, D-3, D-4)

- **AC-17** WHILE a live or signal run is `running`, `GET /api/v1/runs/{run_id}` and the run's row in `GET /api/v1/runs` shall hold `position`: null while the run is flat, else `side` (`long` or `short`), `volume` (lots), `price` (average entry), `floating_usd` and `as_of` (UTC, `YYYY-MM-DDTHH:MM:SSZ`), as the run's account read them at its last stored bar of its lowest timeframe (`B3-live-runner` AC-22); every other run shall answer `position` null (D-4). (covers `B3.9`, `BTS-1.12`) *Changed after this spec was done, by B1-independent-positions AC-53, AC-54 (D-10), 2026-12-17: a running hedging run answers `position` null and holds its open positions in `open_positions` (`count`, `floating_usd`, `as_of`); every other run answers `open_positions` null.*
- **AC-18** WHILE a live or signal run is `running`, the key stats shall show `B2-run-panels` AC-17's stats with Net P&L labelled `Net P&L, closed trades`, then after it `Open P&L`: `floating_usd` signed in USD with its colour and sign, then `▲ Long` or `▼ Short`, the volume and `at <price>` in the instrument's digits, or `—` and `Flat` while `position` is null. (covers `B3.9`, `BTS-1.37`) *Changed after this spec was done, by B1-independent-positions AC-58, 2026-12-17: for a running hedging run, Open P&L is `open_positions.floating_usd` followed by `<n> open` in place of side, volume and price.*
- **AC-19** WHILE a live or signal run is `running`, the key stats shall show trades as `<closed> closed · 1 open` while it holds a position (`<closed> closed` while flat) and, last, `Running for <length>` since its start, the length written as `B2-run-panels` AC-10 writes lengths. (covers `B3.9`) *Changed after this spec was done, by B1-independent-positions AC-59, 2026-12-17: a running hedging run reads `<closed> closed · <n> open`, `n` its open positions.*
- **AC-20** The run viewer shall show a live or signal run's Equity pane as the run's stored balance curve of closed trades, and its Drawdown pane and legend rows Equity and Drawdown, as for a backtest (D-3). (covers `B3.9`)

### Runs page (BTS-1.12, BTS-1.31)

- **AC-21** WHILE runs of the type and strategy the Runs page's path names are `running`, the page shall show above History a `Live now <n>` table with columns Status (`● Live` or `● Signal`, or `⚠ Terminal off` as AC-13 decides), Kind, Strategy, Symbol · TF, Started, Requester, Trades (`<closed>`, `+ 1 open` while it holds a position), Net, USD and Open P&L, USD (`—` while flat), oldest start first, each row opening `/runs/<run_id>`. (covers `B3.9`, `BTS-1.12`, `BTS-1.31`) *Changed after this spec was done, by B3-live-launcher AC-33 (D-5), 2026-12-14: while the run has a stop request, the status reads `◌ Stopping…` instead.* *Changed after this spec was done, by B1-independent-positions AC-60, 2026-12-17: a running hedging run's row shows `+ <n> open` and its Open P&L from `open_positions`.*
- **AC-22** WHILE the Runs page is open, the Live now table shall show within 5 s **[P]** each row's trades, net and open P&L as a reload would, add a run that starts and drop a run that ends. (covers `B3.9`, `BTS-1.37`)
- **AC-23** IF no run of the selection is `running`, THEN the Runs page shall show no Live now table. (covers `B3.9`)
- **AC-24** The History table shall add the columns Kind (`backtest`, `live` or `signal`) after Created and Status (`✓ Completed`, `■ Stopped` or `✕ Failed`) after Kind, and shall leave out `running` live and signal runs, which Live now lists, as AC-29 answers them. (covers `B3.9`, `BTS-1.31`)

### Language, access and server

- **AC-25** The run viewer and the Runs page shall show every label, status and button of this spec in English and Russian by the language switch (`B2-run-viewer` B2.12). (covers `B3.9`, `B2.12`)
- **AC-26** WHERE the target file sets `PUBLIC_HOST` and `PUBLIC_ACCESS` is `read-only`, empty or absent, a run viewer opened at the public address shall get the updates of AC-1 and the states of AC-10–AC-14 as it does locally (D-2). (covers `B3.9`, `BTS-1.11`, `ARCH-6.10`)
- **AC-27** WHEN `./deploy.sh server` has exited 0 and the EURUSD market is open, the link of a `running` signal run of `strategies/sample_ma_cross/eurusd_m1.json` opened over HTTPS on a desktop browser and on a phone shall show `● Signal · updated <time>` and a new M1 bar within 65 s **[P]** of opening, with no reload. (covers `B3.9`, `ARCH-2.5`)

### API additions (D-4, D-6)

- **AC-28** WHILE a live or signal run is `running`, `GET /api/v1/runs/{run_id}` and the run's row in `GET /api/v1/runs` shall hold `terminal_off_since`: the UTC time (`YYYY-MM-DDTHH:MM:SSZ`) of the terminal-lost row that makes AC-13's status `⚠ Terminal off`, or null when AC-13 does not apply; every other run shall answer `terminal_off_since` null (D-4). (covers `B3.9`, `BTS-1.37`)
- **AC-29** WHEN `GET /api/v1/runs` gets `running=false`, the API shall leave every `running` run out of `runs` and `total`, and filter, sort and page the other runs as it does without `running`; with `running=true` it shall answer only `running` runs (D-6). (covers `B3.9`, `BTS-1.31`)

## 6. Edge cases

- 6.1 Weekend or holiday → no new bars; the status keeps `● Live · updated <time>` of the last update while the page reaches the server, not Reconnecting (AC-10, AC-11).
- 6.2 A deploy restarts `api` and the `live` service → the page shows Reconnecting, then the catch-up bars the run stored meanwhile (AC-12).
- 6.3 The run ends while the page shows Reconnecting → on reconnect, the ended state (AC-12, AC-14).
- 6.4 Chart timeframe above M1 (H4 at a wide view) → the newest H4 candle grows as bars of the run's lowest timeframe arrive, as the chart endpoint builds it from them (AC-1).
- 6.5 A page left open for a week → the chart still loads per view (`B2-run-viewer` AC-27, AC-28); Whole run reaches the newest bar.
- 6.6 Two tabs on one run → each updates on its own.
- 6.7 A selected row when new rows arrive above it on page 1 → it moves down and stays selected (AC-2).
- 6.8 A strategy that records a signal every M1 step → one Signals row and count update per minute (AC-1).
- 6.9 A run stored `stopped` before this spec → opens with `■ Stopped`, no stream (AC-8, AC-9).
- 6.10 Terminal back before the page opened → the back row follows the lost row, so the status is `● Live` (AC-13).
- 6.11 A live run's position closed by hand on MT5 → recorded as the run's trade at its next read (`B3-live-runner` 6.4); Open P&L shows `Flat` after the update (AC-18).
- 6.12 The selection on Runs names a strategy with no running run → no Live now table (AC-23).
- 6.13 The `live` service restarts during an outage → the resumed run's resume row ends `⚠ Terminal off`; if MT5 still does not answer, the run's new terminal-lost row 60 s later shows it again (AC-13, AC-28).

## 7. Non-functional requirements

- 7.1 Load on the terminal: updates read only what the run already stores; no MT5 request is added (ARCH-3.6).
- 7.2 Memory: with 5 **[P]** run viewers of running runs open at once, `api` stays within its 300 MiB budget (`B0-deploy-skeleton` 7.5).
- 7.3 Accessibility: the status is in a polite live region, so a screen reader announces a change of state, not every `updated` time.
- 7.4 Responsiveness: an update draws without a visible reload of the chart or tables, and the page stays responsive as `B2.4` requires.

## 8. Inputs (provenance)

- 8.1 Bars, chart elements, orders, trades, signals, log and equity of a running run — [reused: `B3-live-runner` D-1, `B3-live-events`, run folder]
- 8.2 Run status, mode, requester and start — [reused: `B3-live-runner` D-2, run index]
- 8.3 Open position and floating P&L — [reused: `B3-live-runner` AC-22, the reads the run already makes of MT5 or its simulated broker]
- 8.4 Terminal outage state — [deterministic: the run's log rows of `B3-live-events` AC-10, AC-11]
- 8.5 Chart bars at the chart timeframe — [reused: `B2-run-viewer` AC-9–AC-15]
- 8.6 Local time zone — [deterministic: the browser's, ARCH-7.6]

## 9. Untrusted inputs

- 9.1 MT5 return-code comments and error texts in log rows and a failed run's error, and strategy signal names and texts — shown as text, escaped as every log message and table cell is (`B3-live-events` 9.1, 9.2); never run or followed.
- 9.2 Run IDs in paths — checked against the run ID format before any read, as every run endpoint does.

## 10. Decisions

- **D-1** Updates reach the page as one server-sent event stream per open running run, served by `api` from what the `live` service already stores (run folder, run log, run index); after a reconnect the page reloads what it shows before it appends again. No new service, broker or channel between `live` and `api`. The stream is for the web UI only: outside the v1 contract and MCP. Why: a running run changes once a minute at most per bar, one stream carries every kind of change, and `api` already reads these files (`react-spa` skill rule 7). Rejected: polling every endpoint every few seconds — a dozen Parquet reads per page per poll; WebSocket — two-way is not needed and the proxy needs more; a message broker — one more service for a few events a minute.
- **D-2** **[P]** The update stream is a read path: the read-only proxy passes it, unbuffered, so a public run link shows a running run updating. `implement` adds it to ARCH-6.10's allowlist. Why: run links are what the assistant sends (BTS-1.11), and a live link that never moves looks broken. Rejected: private — the public link of a live run would be a frozen snapshot.
- **D-3** A live or signal run's legend and panes are Equity, the run's stored balance of closed trades, and Drawdown, as for a backtest; the open position's floating P&L shows only in the key stats; the Demo account equity pane is dropped for now (founder, 2026-12-14). `implement` removes that pane from `DESIGN.md` (Live runs, chart elements table) and adds the `● Signal` label to its Live state. Why: one curve meaning one thing across every run; floating P&L in the curve would need a new stored series and would still show closed values for the past. Rejected: floating P&L at the curve's newest point — a line that changes between trades and differs from the stored curve on reload; the demo account's equity — every run's P&L together, and nothing stores it.
- **D-4** **[P]** A running run's open position (side, volume, average price, floating P&L in USD and the time it was read) and the time its terminal went off (AC-28; founder, 2026-12-14) are part of `GET /api/v1/runs/{run_id}` and of the run's row in `GET /api/v1/runs`, as fields `position` and `terminal_off_since`; this is an addition to the v1 contract, which `implement` rewrites (ARCH-5.1). Why: Live now and the viewer need it, and the morning brief's `since` summary needs open positions with floating P&L (`B4-api` D-3), so one shape serves all three. Live now reads both from the run list alone. Rejected: a UI-only endpoint — `agents` would need a second shape for the same position; Live now reading each running run's `GET /api/v1/runs/{run_id}` — one request per running run per refresh.
- **D-5** **[P]** A live or signal run's tables open newest first; backtests keep oldest first (`B6-table-navigation` AC-7). Why: the admin watching a run checks what just happened, and new rows then appear on the first page. Rejected: oldest first — every new row lands on the last page, out of sight.

- **D-6** `GET /api/v1/runs` takes an optional `running` filter (AC-29), an addition to the v1 contract, which `implement` rewrites (ARCH-5.1); History asks with `running=false` (founder, 2026-12-14). Why: History pages and counts on the server, so running runs must be left out there; `status` takes one value only. Rejected: leaving them out in the browser — pages come out short and `total` wrong; `status` taking several values — a change of the parameter's type, which the contract check counts as a break.

## 11. Open questions

_None._
