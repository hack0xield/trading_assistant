# B6: Table navigation: pager on top, sort by #, chart to row

- Status: done
- Stage: `B6.3`, `B6.4`, `B6.5` — Done when: "each item is deployed and running on the server."
- Supersedes: `B2-run-panels` D-3, for sorting by # only (D-1)
- Changed later: B6-one-paint (2026-12-13, after this spec was done): AC-15, 3.8, 6.18
- Changed later: B3-live-view (2026-12-14, after this spec was done): AC-7

## 1. Problem and motivation

- 1.1 The trades, orders, signals and log tables show their range and ‹ › only under the rows (`B2-run-panels`, `DESIGN.md` Tables: "paging in a footer bar"). On a page of 50 rows the admin (the founder) scrolls to the bottom to turn it (found in use, 2026-12-12).
- 1.2 The tables show oldest first only, and the API pages only in file order (`B2-run-panels` AC-4, AC-5, D-3: "No column sorting"). The latest trades of a 6-year run sit on its last page, so reading a run from its end takes paging through all of it.
- 1.3 A table row moves the chart to its trade or time (`B2-run-panels` AC-26, AC-27), but nothing leads back: the admin sees a trade on the chart, reads it in the tooltip (`B6-crowded-markers` AC-5), and then has to page through the Trades table to find its row.
- 1.4 Orders have no markers on the chart: limit and stop orders are dashed price lines (`B2-run-viewer` AC-32), and market orders show only as trade entries. B6.5's "order marker" has nothing to click yet (3.1).
- 1.5 The chart's ‹ › go from trade to trade (`B2-run-viewer` AC-62, AC-63), but the highlighted row stays on the trade a row or bar click selected, so after a few presses the table and the chart show different trades (founder, 2026-12-12).

## 2. Goals

- 2.1 A table turns its page from above the rows as well as from below.
- 2.2 The trades, orders and signals tables read from either end, a page at a time, with the server doing the paging.
- 2.3 A click on a trade on the chart finds its row: tab, page and highlight, without moving the chart.
- 2.4 After ‹ or ›, the highlighted row is the trade the chart went to.

## 3. Non-goals

- 3.1 `B6.5` for orders: a click on an order's dashed line opening its row — orders have no markers (1.4); a line needs its own hit test, and an order event's place in the whole orders file, which the API doesn't answer (the chart loads only limit and stop rows); Later.
- 3.2 Sorting the Log tab — B6.4 names trades, orders and signals; the Log tab gets only the top bar (AC-1); Later.
- 3.3 Sorting by any column other than # (Order ID for orders) — B6.4 asks only for reading a run from its end.
- 3.4 Keeping a table's order across a reload or in the URL — each run opens oldest first (AC-7).
- 3.5 Turning to the highlighted row's page when its table flips — the highlight stays wherever the row shows (AC-12).
- 3.6 Reaching a chart marker from the keyboard — every trade is reachable by keyboard through its row (`B2-run-panels` AC-26).
- 3.7 An MCP tool for paged trades — that is B4.13; this spec adds `sort` to the REST endpoints only.
- 3.8 A pan inside the drawn range while a jump waits leaves the chart request on the jump's range, so the late load, or a Retry after its failure, draws only the jump's bars under the panned view — a defect of `B6-chart-jumps` (with `B2-run-viewer` AC-28), not of this spec; copying it into the bar click would break AC-27; Later: `B6.6`. *Changed after this spec was done, by B6-one-paint AC-12–AC-14, 2026-12-13: a pan that drops a waiting jump puts the request back on the drawn bars, so the jump's answer is never drawn and its failed load's strip goes.*

## 4. User stories

- 4.1 As the admin, I flip Trades to newest first and read a 6-year run from its last trade back, turning pages from the bar above the rows.
- 4.2 As the admin, I click a busy bar on the chart, and the Trades tab opens at the page of the bar's first trade with its row highlighted, while the chart stays where it was.
- 4.3 As the admin, I press › through the trades after a bar click, and the highlight in the Trades table follows each trade, turning its page when the next trade is on the next page.

## 5. Acceptance criteria

### Pager on top

- **AC-1** WHILE the Trades, Orders, Signals or Log tab shows rows, the run viewer shall show above them a bar with the times caption of `B2-run-panels` AC-29 on its left and, on its right, the same range text (`<from>–<to> of <total>`) and ‹ › buttons as the bar under the rows, on every layout. (covers `B6.3`, `BTS-1.35`)
- **AC-2** WHEN the admin presses ‹ or › in the bar above or under the rows, the run viewer shall show the previous or next page, and both bars shall show its range. (covers `B6.3`, `BTS-1.35`)

### Paging in either order (API)

- **AC-3** WHERE `GET /api/v1/runs/{run_id}/trades`, `/orders` or `/signals` is given `sort=desc`, the API shall answer the rows in reverse file order, with `offset` counted from the last row, `total` as without `sort`, and each trade's and signal's `number` still its 1-based place in the file (D-1). (covers `B6.4`, `BTS-1.35`)
- **AC-4** WHERE those endpoints are given `sort=asc` or no `sort`, the API shall answer as `B2-run-panels` AC-3–AC-5 say. (covers `B6.4`)
- **AC-5** WHERE `/orders` is given both `type` and `sort=desc`, the API shall answer the rows of those types in reverse file order, with `total` counting the rows of those types. (covers `B6.4`)
- **AC-6** IF `sort` is any value other than `asc` or `desc`, THEN the API shall answer 422 and read no run file. (covers `B6.4`)

### Sort by # (UI)

- **AC-7** WHEN the run viewer opens a run, the Trades, Orders and Signals tables shall each show their rows oldest first, in file order. (covers `B6.4`, `BTS-1.35`) *Changed after this spec was done, by B3-live-view AC-4 (D-5), 2026-12-14: a live or signal run's Trades, Orders and Signals tables open newest first; backtests keep oldest first.*
- **AC-8** WHILE the viewport is 768 px or wider, the run viewer shall show the # header of the Trades and Signals tables and the Order ID header of the Orders table as a button reading `<header> ↑` while its table shows oldest first and `<header> ↓` while it shows newest first, its header cell carrying `aria-sort` `ascending` or `descending` to match. (covers `B6.4`, `BTS-1.35`)
- **AC-9** WHILE the viewport is narrower than 768 px, the bar above the rows of the Trades, Orders and Signals tables shall show a button reading `↑ Oldest first` while its table shows oldest first and `↓ Newest first` while it shows newest first. (covers `B6.4`, `BTS-1.35`)
- **AC-10** WHEN the admin presses the button of AC-8 or AC-9, the run viewer shall flip that table between oldest and newest first and show the first page of the new order, leaving the other tables' order and page as they were. (covers `B6.4`, `BTS-1.35`)
- **AC-11** WHILE a table shows newest first, its page k (from 1) shall hold its rows from place `N − 50(k−1)` down to place `max(1, N − 50k + 1)` in file order, `N` its total, and its range text shall read as for oldest first (`1–50 of <N>` on the first page). (covers `B6.4`, `BTS-1.35`)
- **AC-12** WHILE a row is highlighted, WHEN the admin flips its table, the run viewer shall keep the row highlighted on whatever page shows it, and shall not turn to that page. (covers `B6.4`)
- **AC-13** The words `Oldest first` and `Newest first` shall come from the interface dictionaries, in Russian `Сначала старые` and `Сначала новые` **[P]**. (covers `B6.4`, `BTS-1.45`)

### Chart to row

- **AC-14** WHEN the admin clicks a chart bar for which the trade tooltip of `B6-crowded-markers` AC-5 lists at least one trade, the run viewer shall open the Trades tab at the page that holds the trade on the tooltip's first line, in that table's current order, and highlight its row: for trade `n` of `N`, the page at offset `⌊(n−1)/50⌋·50` oldest first, or `⌊(N−n)/50⌋·50` newest first (D-2). (covers `B6.5`, `BTS-1.32`, `BTS-1.35`)
- **AC-15** WHEN AC-14 selects a trade, the chart shall keep its view and price scale and make no load, except when the click drops a waiting jump (AC-27) and the drawn bars don't cover the kept view: then it shall load the view's range as a pan's load does (`B2-run-viewer` AC-28), and the dropped jump shall not land (6.20). (covers `B6.5`) *Changed after this spec was done, by B6-one-paint AC-12, 2026-12-13: the click also loads the view's range when the view was zoomed since the drawn bars were drawn, a zoom just before ‹ › included; a dropped Whole run, − or + counts as a dropped jump.*
- **AC-16** WHEN AC-14 has selected trade `n` and the admin presses › or ‹ with no pan or zoom since, the run viewer shall move to trade `n+1` or `n−1`, as after a click on trade `n`'s row (`B2-run-viewer` AC-63). (covers `B6.5`, `BTS-1.32`)
- **AC-17** WHILE the viewport is narrower than 768 px, WHEN AC-14 selects trade `n`, the chart header shall show `#<n> of <N>` (`B2-run-panels` AC-36). (covers `B6.5`)
- **AC-18** WHILE the viewport is 768 px or wider, WHEN AC-14 highlights a row that is not wholly inside the viewport, the run viewer shall scroll the page only as far as brings the row wholly into view. (covers `B6.5`)
- **AC-19** WHILE the viewport is 768 px or wider, WHEN AC-14 highlights a row already wholly inside the viewport, the run viewer shall not scroll the page. (covers `B6.5`)
- **AC-20** WHILE the viewport is narrower than 768 px, WHEN AC-14 selects a trade, the run viewer shall not scroll the page, so the chart and its tooltip stay in view. (covers `B6.5`)
- **AC-21** IF the admin clicks a chart bar for which the tooltip of `B6-crowded-markers` AC-5 lists no trade (no trade marker, or only markers hidden in the legend), THEN the run viewer shall change neither the open tab, its page, the highlighted row nor the chart's view. (covers `B6.5`)

### Server

- **AC-22** WHEN `./deploy.sh server` has exited 0, on run `01M9HMJFQ3YG769PP3G0SHT4GJ`, or a run that `./bt.sh server run strategies/margin_zone_e50/eurusd_a.json --from 2021-01-01 --to 2025-12-31` prints **[P]**, pressing the Trades # header shall show the run's last trade in the first row, and › in the bar above the rows shall then show `51–100 of <N>`. (covers `B6.3`, `B6.4`, `BTS-1.35`)
- **AC-23** WHEN `./deploy.sh server` has exited 0, on the run of AC-22 with Trades newest first and its second page shown, a click on the last trade's marker on the chart shall show page 1 with the last trade's row highlighted. (covers `B6.5`, `BTS-1.32`)

### ‹ › and the row highlight

- **AC-24** WHEN the admin presses ‹ or › and it goes to trade `n` (`B2-run-viewer` AC-62, AC-63), the run viewer shall highlight trade `n`'s row and no other row, at the press, whether or not its jump is later dropped (`B6-chart-jumps` AC-11) (D-3). (covers `B6.5`, `BTS-1.35`)
- **AC-25** WHEN AC-24 highlights trade `n`, the Trades table shall show the page that holds it in the table's current order, by the page rule of AC-14. (covers `B6.5`, `BTS-1.35`)
- **AC-26** WHEN AC-24 highlights trade `n`, the run viewer shall keep the open tab and shall not scroll the page (D-3). (covers `B6.5`)

### Bar click and a waiting jump

- **AC-27** WHILE a jump of ‹ ›, a row click or any other cause waits for its load (`B6-chart-jumps` AC-7), WHEN AC-14 selects a trade, the run viewer shall drop the waiting jump as a pan does (`B6-chart-jumps` AC-11), so that when its load arrives the chart keeps the view and price scale of AC-15 (D-4). (covers `B6.5`)
- **AC-28** WHILE a jump waits for its load, WHEN the admin clicks a bar for which AC-21 applies, the run viewer shall keep the jump waiting, so its load places it by `B6-chart-jumps` AC-9 **[P]** (D-4). (covers `B6.5`)

## 6. Edge cases

- 6.1 A table with 50 rows or fewer → both bars show `1–<N> of <N>` with ‹ › disabled, as the bar under the rows does now; flipping reverses the one page.
- 6.2 A table with no rows → no bars and no sort button; the empty text of `B2-run-panels` AC-30, AC-31 shows as before.
- 6.3 A crowded bar (`B6-crowded-markers` AC-1) → the trade on the tooltip's first line: the earliest entry, then the lowest # (AC-14).
- 6.4 A bar holding only exits, or a trade that enters on one bar and exits on another → a click on either bar finds that trade, as the tooltip lists it on both (`B6-crowded-markers` 6.3).
- 6.5 A drag or pinch on the chart → a pan or zoom, not a click; nothing is selected.
- 6.6 A click while the Log or Run details tab is open → the Trades tab opens (AC-14).
- 6.7 The trades page is still loading or fails after a marker click → its skeleton or error strip shows (`B2-run-panels` AC-34); the row is highlighted once its page arrives, after Retry too.
- 6.8 A click on the bar of the trade already highlighted → the same tab, page and highlight; nothing moves.
- 6.9 Flipping a table while its page is still loading → the first page of the new order shows when it arrives; the old answer is not shown.
- 6.10 A run stored before `B1-execution` with no `orders.parquet` → the Orders tab is empty and has no sort button (6.2); `sort=desc` answers an empty list as `sort=asc` does.
- 6.11 A phone → the top bar's buttons are 44 px tall and the page doesn't scroll sideways from 360 px (`B2-run-panels` AC-38); a tap on a marker bar both shows the tooltip (`B6-crowded-markers` 6.11) and selects the trade (AC-14, AC-20).
- 6.12 Ties in file order → none: rows are ordered by their place in the file, which is unique.
- 6.13 Trades flipped to newest first, then › → the page holding the next trade in the newest-first order (AC-25); the flip itself turns no page (AC-12).
- 6.14 The page of the trade ‹ › goes to is still loading or fails → its skeleton or error strip shows, as in 6.7; the row is highlighted once its page arrives.
- 6.15 An order, signal or log row is highlighted, then ‹ or › → that row loses its highlight and trade `n`'s row has it (AC-24), seen when the Trades tab is opened.
- 6.16 ‹ or › disabled (`B2-run-viewer` AC-64) → nothing is pressed; the highlight and pages stay.
- 6.17 › to a trade whose jump needs a load, then a bar click before the load answers → the jump is dropped (AC-27); when the load arrives the chart keeps the clicked view, and the highlight, the phone header `#<m> of <N>` and the next ‹ › follow the clicked trade `m` (AC-14, AC-16, AC-17).
- 6.18 A bar click on a trade while the waiting jump's load has failed (`B6-chart-jumps` AC-12) → the failed jump is dropped (AC-27); the error strip and its Retry for that load go away; the drawn bars, view and price scale stay; no jump lands and no load is made, unless the drawn bars don't cover the kept view (AC-15, 6.20). This differs from a pan inside the drawn range, which keeps the failed load's strip (3.8). *Changed after this spec was done, by B6-one-paint AC-12, AC-14, 2026-12-13: the click also loads when the view was zoomed since the drawn bars were drawn; a pan that drops the failed jump removes its strip too.*
- 6.19 A bar click with no trade while a jump waits → the jump stays and lands (AC-28); the highlight is already on the jump's trade when ‹ › started it (AC-24), so table and chart agree.
- 6.20 A pan out of the loaded range, then ‹ or › within 200 ms (the jump's load replaces the pan's load not yet asked), then a bar click on trade `m` before the jump's load answers or after it fails → the jump is dropped (AC-27); the drawn bars don't cover the panned view, so the click loads the view's range as a pan's load does (`B2-run-viewer` AC-28); the view and price scale stay, `#m` is highlighted, and the dropped jump never lands (AC-15, founder, 2026-12-12).

## 7. Non-functional requirements

- 7.1 Performance: a `sort=desc` page of the 166,874-row `orders.parquet` of the `B6-crowded-markers` AC-15 run shall keep `api` within its 300 MiB budget (`B0-deploy-skeleton` 7.5), as an oldest-first page does (`backtester/INSIGHTS.md` 2026-12-12, `_page`).
- 7.2 Performance: a marker click finds its trade from the per-bar trade index the tooltip already builds (`B6-crowded-markers` 7.2), not by scanning all trades.
- 7.3 Accessibility: the sort buttons are reachable and pressed from the keyboard, and their order shows as an arrow and `aria-sort`, never as colour alone (`DESIGN.md`).
- 7.4 Load on the terminal: none. Every request reads the run folder only.

## 8. Inputs (provenance)

- 8.1 Trade, order and signal pages and their `total` — [reused: `B2-run-panels` AC-3–AC-5 endpoints]
- 8.2 Newest-first pages — [deterministic: `trades.parquet`, `orders.parquet`, `signals.parquet` in the run folder, read from the end]
- 8.3 The trades of a chart bar and their order — [reused: `B6-crowded-markers` AC-5 tooltip index]
- 8.4 The page of trade `n` — [deterministic: computed in the browser from `n`, `N` and the table's order]
- 8.5 The table pager, row highlight and ‹ › step — [reused: `B2-run-panels` AC-20–AC-26, `B2-run-viewer` AC-63]
- 8.6 The trade ‹ › goes to — [reused: `B2-run-viewer` AC-62, AC-63 step]

## 9. Untrusted inputs

- 9.1 The `sort` query value, from anyone on the internet through the public proxy (`B2-run-viewer` D-2) → only `asc` or `desc`, refused with 422 before any run file is read (AC-6); data, never instructions: never run, followed or shown unescaped.

## 10. Decisions

- **D-1** **[P]** Newest-first paging happens on the server: the trades, orders and signals endpoints take `sort=asc|desc`, `desc` counting `offset` from the last row, and a row's `number` stays its place in the file. This replaces `B2-run-panels` D-3's "No column sorting" for # only. Why: the browser gets a newest page in one request without knowing `total` first, and the assistant gets "the last 10 trades" the same way (B4.13). Rejected: the browser working out reversed offsets from `total` with today's API — a first request for `total`, then the page reversed by hand in every client; sorting the whole list in the browser — 166,874 order rows (`B2-run-viewer` D-5).
- **D-2** **[P]** A click anywhere in a chart bar's column that the trade tooltip lists trades for selects the tooltip's first trade, and moves nothing on the chart. Why: the tooltip already tells which trades a bar holds, so the click opens exactly what the admin read; the trade is already in view, so a jump would only move the view. Rejected: a hit test on the marker glyph — markers are a few pixels and merged on crowded bars; moving the chart as a row click does — the view the admin clicked in would change under them.

- **D-3** **[P]** ‹ and › move the row highlight and the Trades page with the trade they go to, but keep the open tab and never scroll the page (founder, 2026-12-12, for the highlight; the rest [P]). This changes `B2-run-panels` AC-26's "until another row is clicked". Why: the admin's eyes are on the chart while pressing; a tab switch or a scroll on every press would move it or replace what another tab shows, while the page turn keeps the highlight findable. Rejected: opening the Trades tab on each press — the admin may be reading the Log beside the chart; scrolling as a bar click does (AC-18) — the chart would leave the screen on each press; moving the highlight only when the view lands — a dropped jump would leave the table on the old trade though the next press counts from the new one.
- **D-4** A chart-bar click that selects a trade (AC-14) drops a waiting jump, as a pan does (founder, 2026-12-12); a bar click with no trade (AC-21) leaves it waiting **[P]**. This adds the bar click to the list of `B6-chart-jumps` AC-11. Why: the click is the admin's latest choice of trade; a jump landing after it would move the chart off the clicked trade and turn auto-scale on, while the highlight and the next ‹ › stay on the clicked one, against AC-15, D-2 and goal 2.4. A bar click with no trade selects nothing, so the jump the admin started is still their latest choice. Rejected: letting the jump land and moving the highlight back to its trade — the click the admin made last would be undone by a load they can't see; dropping the jump on any bar click — a click on an empty bar would cancel a ‹ › press for no visible reason.

## 11. Open questions

_None._
