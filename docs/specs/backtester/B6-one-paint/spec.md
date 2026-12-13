# B6: One paint per action: chart moves and table flips draw once

- Status: done
- Stage: `B6.6`, `B6.7` — Done when: "each item is deployed and running on the server."
- Supersedes: `B6-chart-jumps` D-4 (D-1)

## 1. Problem and motivation

- 1.1 A trade jump draws twice (bug 2.1 in `bugs/bugs_2026-12-13.md`, found 2026-12-13 on run `01M9PXQARGP6MQ7AWS3A9BH89G`, trade 2). From Whole run it lands at once on the H4 bars already drawn, then 0.38 s later redraws the same time range on M5 bars: the buy arrow moves about 6 px left and 10 px up, candles turn into a band, element corners move. From trade 1's view it lands on M1 bars (13,400), then 0.74 s after the click redraws on M5 bars. The admin (the founder) sees the chart change under them after it has settled.
- 1.2 Cause, from the code (2026-12-13):
  - Two rules pick the range the chart loads. A jump loads its padded target plus 4 days on each side (`B6-chart-jumps` AC-7, D-4); any other view loads itself plus one view width on each side (`B2-run-viewer` AC-27, D-1). The server picks the chart timeframe from the range's length (`B2-run-viewer` AC-9), so the two answers come at different timeframes.
  - A landed jump reports itself as a zoom, so 200 ms later the view's own rule loads again even when the drawn bars cover the view.
  - A jump lands without a load when the drawn bars are fine enough (`B6-chart-jumps` AC-10), so the bars it lands on depend on the view it started from: H4 from Whole run, M1 from trade 1. `B2-run-viewer` AC-94 already asks pans and zooms to draw a range the same whatever path reached it; jumps don't.
  - `B6-chart-jumps` 3.7 left the reload after a jump in place because it "keeps the view, so it shows nothing" (`B2-run-viewer` AC-92). It keeps the time range, but the bars, the markers on them and the auto-scaled price range change.
- 1.3 Whole run, − and + have the same two-step path: they move the view at once on the bars drawn for the old view, then load the new view's bars 200 ms later and redraw. Whole run from a close view shows a mostly empty chart in between (found in the code, 2026-12-13).
- 1.4 A pan, or a wheel zoom followed by ‹ or › within 200 ms, that drops a waiting jump leaves the jump's load as the chart's request, so its late answer, or a Retry after its failure, draws the jump's bars under the view the admin kept (`B6.6`, `B6-table-navigation` 3.8).
- 1.5 The first flip of a table's order makes the page jump (bug 4.1, 2026-12-13): for one or two frames the table turns into a three-line skeleton without its pager bars, the page gets shorter, the browser scrolls up by about 95 px, then the rows arrive and it scrolls back. Later flips find both orders cached and don't jump. Cause: while a page of an order not loaded before is loading, the table has no `total`, so the whole table, bars included, gives way to the skeleton (`B6-table-navigation` 6.9 forbids showing the old order's rows).
- 1.6 These are one defect: the end state is right, but the screen passes through a wrong one first. Earlier bugs of the same kind were fixed one at a time: a jump that moved the view up to three times (`B6-chart-jumps` 1.3), a reload that moved the view (`B2-run-viewer` D-9), a price axis that narrowed after a load (`B2-run-viewer` D-10), markers placed on a previous load's indexes (`B2-run-viewer` AC-30). The tests pass the defect: they mock instant answers and check only where the view ends. For example, the test of `B6-chart-jumps` AC-7–AC-9 allows a third chart answer, and the test of AC-10 counts loads before the 200 ms debounce has run.

## 2. Goals

- 2.1 Each row click, ‹ ›, Whole run, − or + changes the chart once, onto the bars of the view it shows.
- 2.2 A jump to a row or trade shows the same bars and view whichever view it starts from.
- 2.3 A dropped jump or view change never draws its bars under the view the admin kept.
- 2.4 Flipping a table's order never moves the page; the first flip is as quick as later ones.
- 2.5 The rule "one action changes the screen once" is written where later work reads it, and the tests check the path to the end state, not only the end state.

## 3. Non-goals

- 3.1 Wheel, pinch and drag — they follow the pointer at once on the bars drawn, then load after a 200 ms pause (`B2-run-viewer` AC-28, AC-93); a gesture can't wait for bars (D-2).
- 3.2 Loading a jump's bars ahead, when the pointer rests on a row or it gets keyboard focus, or the trades next to the one ‹ › went to — the jump waits for its load once (0.10–0.14 s locally, `B6-chart-jumps` 3.4) and then draws once; Later (founder, 2026-12-13).
- 3.3 A timeframe rule aimed at readable candle widths — a jump lands on the timeframe `B2-run-viewer` AC-9 gives, which can draw bars thinner than a pixel (`B2-run-viewer` D-9, 6.29); Later (founder, 2026-12-13).
- 3.4 A last page with fewer rows making the page shorter — the content changes; nothing in between is drawn (founder, 2026-12-13).
- 3.5 The range text of a page in the same order that is still loading — it shows the new range over the previous page's rows until the answer arrives (`B2-run-panels`); a label lag, no layout change; Later.
- 3.6 A loading indicator while a view change waits — as `B6-chart-jumps` 3.4; Whole run is usually answered from the open's load (AC-7).
- 3.7 The Log tab — it has no order to flip (`B6-table-navigation` 3.2).
- 3.8 Live runs (B3) — not built; they follow D-3 when they are.

## 4. User stories

- 4.1 As the admin, I click trade 2's row from Whole run, then again after trade 1, and both times the chart moves once to the same M5 view and stays still.
- 4.2 As the admin, I press Whole run from a close view and see the whole run at once, as it opened.
- 4.3 As the admin, I scroll to the Orders table and flip it, and the page stays where it was.

## 5. Acceptance criteria

### One load rule for the chart's own moves

- **AC-1** WHEN a jump starts (`B6-chart-jumps` AC-1, AC-2: a row click or Enter, ‹ or ›), the run viewer shall ask for the range that its target padded in time, `[from − pad, to + pad]`, would load as a view (one view width on each side, `B2-run-viewer` AC-27), widened where needed to reach 4 days past the padded target on each side (D-1). (covers `B6.7`, `BTS-1.32`)
- **AC-2** WHEN the answer to the range of AC-1 arrives, the chart shall draw it and move the view once, as `B6-chart-jumps` AC-4–AC-6 and AC-9 count and place it, on that answer's bars only. (covers `B6.7`, `BTS-1.32`)
- **AC-3** WHEN a jump has landed, the run viewer shall make no chart load until the admin pans out of the loaded range or zooms (`B2-run-viewer` AC-28), or starts another view change. (covers `B6.7`)
- **AC-4** WHERE the answer to the range of AC-1 is already held from earlier in the visit to the run, the chart shall land the jump at once from it, with no request. (covers `B6.7`)
- **AC-5** The chart shall land a jump to a given row or trade on the same chart timeframe and the same view, within one bar, whatever view it starts from. (covers `B6.7`, `BTS-1.32`)
- **AC-6** WHEN the admin presses Whole run, − or +, the chart shall keep its view, bars and price scale until the answer to the new view's range (the new view plus one view width on each side) arrives, then draw it and move the view once to the whole period (Whole run) or to the span of `B2-run-viewer` AC-65 or AC-68, with the price scale of `B2-run-viewer` AC-85 or AC-86 (D-2). (covers `B6.7`)
- **AC-7** WHEN the admin presses Whole run after the run's opening load has answered, the chart shall show the whole period at once, on the bars the run opened with, with no request. (covers `B6.7`)
- **AC-8** WHILE a Whole run, − or + waits for its answer, WHEN the admin pans, zooms with the wheel or a pinch, presses Whole run, ‹ or ›, clicks a row, or clicks a chart bar that selects a trade (`B6-table-navigation` AC-14), the run viewer shall drop the waiting change, as `B6-chart-jumps` AC-11 drops a jump. (covers `B6.7`)
- **AC-9** WHILE Whole run, − or + waits for its answer, WHEN the admin presses − or +, the run viewer shall compute the new span from the waiting view, so two quick presses of + show a quarter of the span **[P]**, and + while Whole run waits shows half the whole period. (covers `B6.7`)
- **AC-10** IF the answer a waiting Whole run, − or + needs fails, THEN the run viewer shall keep it waiting, so the answer to Retry in the error strip (`B2-run-viewer` AC-41) lands it. (covers `B6.7`)
- **AC-11** IF the view a Whole run, − or + would move to is the view the chart shows, THEN the run viewer shall neither move the view nor load. (covers `B6.7`)

### Dropped changes keep the view's bars

- **AC-12** WHEN a pan, a wheel or pinch zoom, or a chart-bar click that selects a trade drops a waiting jump or view change, the chart shall end on the bars `B2-run-viewer` AC-28 gives the view the admin has, as if no jump or view change had waited: the drawn bars after a pan inside them with no zoom since they were drawn, else the answer to that view's range. (covers `B6.6`, `BTS-1.32`)
- **AC-13** WHEN the answer to a dropped jump or view change arrives, the chart shall not draw it and shall not move the view. (covers `B6.6`, `BTS-1.32`)
- **AC-14** IF the load of a jump or view change had failed when it is dropped, THEN the run viewer shall remove that load's error strip and its Retry. (covers `B6.6`)

### Every frame shows a whole state

- **AC-15** WHEN the chart draws an answer, it shall show in every animation frame either the bars and visible time range it showed before the draw or the new bars and the time range of AC-2, AC-6 or `B2-run-viewer` AC-92, never the new bars under another time range. (covers `B6.7`, `BTS-1.32`)

### Table flips

- **AC-16** WHEN the Trades, Orders or Signals table's first page arrives in one order, the run viewer shall also load the first page of that table in the other order, one request of up to 50 rows (D-4). (covers `B6.7`, `BTS-1.35`)
- **AC-17** WHEN the admin flips a table whose first page in the new order is already held, the run viewer shall show its rows with no loading placeholder in any frame. (covers `B6.7`, `BTS-1.35`)
- **AC-18** WHILE a flipped table's first page in the new order is loading, the run viewer shall show the bars above and under the rows with the new page's range (`1–<n> of <N>`, `n` the smaller of 50 and `N`) and, in place of the rows, `n` placeholder rows, with no row of the old order (`B6-table-navigation` 6.9). (covers `B6.7`, `BTS-1.35`)
- **AC-19** WHEN the admin flips a table, the page's scroll position shall stay the same in every frame until the new rows show, and the table shall not be shorter in any of those frames than both its height before the flip and its height with the new rows. (covers `B6.7`, `BTS-1.35`)

### Server

- **AC-20** WHEN `./deploy.sh server` has exited 0, on the run that `./bt.sh server run strategies/margin_zone_e50/eurusd_a.json --from 2025-10-01 --to 2026-09-30` prints **[P]**, a click on trade 2's row from Whole run, and a click on it from trade 1's view, shall each show one chart timeframe from the click until no chart load is in flight, the same timeframe for both. (covers `B6.7`, `BTS-1.32`)
- **AC-21** WHEN `./deploy.sh server` has exited 0, on the run of AC-20 with the page scrolled down to the Orders table, the first press of the `Order ID` header shall leave the page's scroll position unchanged in every frame. (covers `B6.7`, `BTS-1.35`)

## 6. Edge cases

- 6.1 A jump while the run's opening load is still loading → it waits for its own load and lands once (`B6-chart-jumps` 6.3, AC-2).
- 6.2 A jump to the view it showed, unmoved since → nothing moves or loads (`B6-chart-jumps` AC-13).
- 6.3 A trade so long that the range of AC-1 loads above the run's lowest timeframe → it lands on those bars and stays on them (AC-3); a later zoom loads finer bars by `B2-run-viewer` AC-28.
- 6.4 Two quick ‹ › presses → the second counts from the waiting trade (`B6-chart-jumps` 6.11) and drops the first jump; only the second lands.
- 6.5 − pressed where the doubled span reaches the whole period → it is Whole run (`B2-run-viewer` AC-65), answered from the opening load (AC-7).
- 6.6 + then − back to the earlier view → the earlier view's answer is held, so − lands at once (AC-6 with the held answer).
- 6.7 A pan out of the loaded range, then ‹ or › within 200 ms, then a pan before the jump's answer → the jump is dropped (AC-12), the panned view's bars load, and the jump's answer is never drawn (AC-13).
- 6.8 A zoom, ‹ or › within 200 ms, then a bar click that selects a trade before the jump's answer → the chart keeps the zoomed view and ends on its bars, not the bars from before the zoom (AC-12, `B6.6`).
- 6.9 The preload of the other order fails → nothing shows; a flip asks again and shows AC-18 meanwhile, then the error strip if it fails again (`B2-run-panels` AC-34).
- 6.10 A table with no rows → no sort button and no preload (`B6-table-navigation` 6.2).
- 6.11 A table of 50 rows or fewer → the preload still asks once (AC-16); the flip reverses the one page.
- 6.12 A flip while the other order's preload is in flight → the placeholder of AC-18 until it arrives.
- 6.13 Flipping a table twice before its page arrives → the first order's page is held (it was shown), so the second flip shows it at once.
- 6.14 A phone → the narrow sort button (`B6-table-navigation` AC-9) flips the same way; the chart scrolls into view on a row tap as before (`B6-chart-jumps` 6.10).
- 6.15 Auto pressed while a view change waits → only the price scale changes; the change still lands (`B6-chart-jumps` 6.9).
- 6.16 Whole run waiting → − is disabled, as on the whole period (AC-9, `B2-run-viewer` AC-65).

## 7. Non-functional requirements

- 7.1 Performance: a jump, Whole run, − or + makes at most one chart load, none when its answer is held (AC-4, AC-7); opening a run adds 3 table requests of at most 50 rows (AC-16).
- 7.2 Testing: each criterion's test records every chart draw, chart load and table render from the action until the run viewer is quiet (no load in flight and the 200 ms debounce over), and asserts the whole sequence, not only the end state (D-3); AC-15, AC-17 and AC-19 are checked in the browser frame by frame.
- 7.3 Regression: the tests of `B6-chart-jumps` AC-1–AC-13, `B2-run-viewer` AC-28, AC-30, AC-92–AC-94 and D-10, and `B6-table-navigation` AC-15, AC-27, 6.9 and 6.18 keep passing; the tests of `B6-chart-jumps` AC-7–AC-10 fail when a chart load follows a landed jump.
- 7.4 Load on the terminal: none. Chart and table loads read the run folder only.
- 7.5 Accessibility: placeholder rows are hidden from screen readers, as the skeleton is now; keyboard use of rows, ‹ › and the sort buttons is unchanged.

## 8. Inputs (provenance)

- 8.1 Chart answers by range, and their timeframe — [reused: `B2-run-viewer` AC-9–AC-12 chart endpoint]
- 8.2 Jump targets, padding and placement — [reused: `B6-chart-jumps` AC-1–AC-6]
- 8.3 Table pages in either order and their `total` — [reused: `B6-table-navigation` AC-3, AC-4]
- 8.4 The range each view change asks for — [deterministic: computed in the browser from 8.2 and the visible range]
- 8.5 The run's whole period — [reused: `B2-run-viewer` run endpoint]

## 9. Untrusted inputs

_None: the feature reads only times and numbers from run files the backtester wrote, through endpoints that already check them (`B2-run-viewer` 9.1, `B6-table-navigation` 9.1)._

## 10. Decisions

- **D-1** One rule decides the bars the chart lands on: every view change the chart makes by itself asks for its view plus one view width on each side (`B2-run-viewer` D-1). A jump, whose view is counted along bars it doesn't have yet, uses its target padded in time as the view, widened to 4 days past the padded target, and lands only on that answer, never on bars drawn for another view; nothing loads after it lands until the admin moves (founder, 2026-12-13). This replaces `B6-chart-jumps` D-4. Why: the jump's rule and the view's own rule gave two answers at different timeframes, and the landed jump asked for the second one, so a jump drew twice (1.2); landing on whatever was drawn made the bars depend on the starting view, against `B2-run-viewer` AC-94. Rejected: loading exactly the counted view's range — the view is counted along bars that must be loaded first, so every jump would need two loads; teaching the UI the server's timeframe rule to skip reloads that change nothing — the rule would live in two places (`B2-run-viewer` D-1, `B6-chart-jumps` 3.7); loading ahead on hover — speed only, not the defect (3.2).
- **D-2** Whole run, − and + wait for their answer and land once, as a jump does (`B6-chart-jumps` D-3); wheel, pinch and drag still move first and load after a pause (founder, 2026-12-13). Why: a button sets a view the chart knows before it moves, so it can wait about 0.1 s; a gesture must follow the pointer. Rejected: moving at once on the drawn bars — Whole run from a close view shows a mostly empty chart until its bars arrive (1.3).
- **D-3** One action changes the screen once: the run viewer never paints an intermediate state, such as bars of another range or timeframe under the target view, or a placeholder of another size than what it replaces; tests check the path to the end state (founder, 2026-12-13). It is principle 2.10 of `backtester/main-spec.md`, and `implement` adds it as a rule of the `react-spa` skill, so later work, live runs (B3) first, follows it. Why: 2.1, 4.1 and the four earlier bugs of 1.6 are one defect, and tests that check only end states pass it. Rejected: fixing each bug where it is found — six of them in three days.
- **D-4** A table's first page is loaded in both orders when the table first shows, and a flipped page that is still loading keeps the table's bars and height with placeholder rows (founder, 2026-12-13). Why: `total` is the same in both orders, so the bars and the row count are known before the answer; it costs 3 requests of at most 50 rows per run open. Rejected: showing the old order's rows while loading — they read as the new order (`B6-table-navigation` 6.9); only keeping the height — the first flip still blinks.

## 11. Open questions

_None._
