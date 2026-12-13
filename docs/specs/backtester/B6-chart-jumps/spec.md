# B6: Chart jumps: one placement, fixed padding, counted along the bars

- Status: done
- Stage: `B6.2` — Done when: "each item is deployed and running on the server."
- Supersedes: `B2-run-viewer` D-1, for the load of a jump only (D-4)
- Changed later: B6-table-navigation (2026-12-12, after this spec was done): AC-11
- Changed later: B6-one-paint (2026-12-13, after this spec was done): AC-7, AC-9, AC-10, 3.7, 7.1, D-4

## 1. Problem and motivation

- 1.1 A click on an order, signal or log row shows the row's time with 10 chart bars on each side (`B2-run-panels` AC-27). The chart timeframe follows the view's span (`B2-run-viewer` AC-9), so each click narrows the next: on the 6-year M1 run `01M9HMJFQ3YG769PP3G0SHT4GJ` (`margin_zone_e50` `eurusd_a`) the first click from Whole run shows 20 D1 bars, the second 20 M5 bars, and every later one 20 M1 bars, `Zoom 157,752×` (found 2026-12-12). The admin (the founder) can't see what led to the order.
- 1.2 The padding is a time span, but the chart draws bars with no space for hours without bars. This strategy places orders at the H4 boundary of Friday's close, so the 10 minutes after such an order are the weekend: half the chart is empty. Trades and ‹ › (`B2-run-viewer` AC-61) show it when their padding reaches into a weekend.
- 1.3 A quick fix (branch `fix/b2-row-jump-view`, not merged) padded by the run's highest timeframe and counted along the bars, but it moved the view up to three times per click: first by time on the bars it had, then by bars once they loaded, then by a bar after a reload. Each step also reset the price scale.

## 2. Goals

- 2.1 A jump shows its target with the same number of bars on each side, whatever the chart showed before.
- 2.2 A weekend, holiday or data gap beside the target takes no space.
- 2.3 The view moves once per jump.
- 2.4 *Dropped 2026-12-12.* See 3.7.

## 3. Non-goals

- 3.1 A padding set per strategy type — the run's highest timeframe fits the runs there are (D-1); Later.
- 3.2 Which trade ‹ or › goes to — `B2-run-viewer` AC-62–AC-64 stay as they are.
- 3.3 −, +, Whole run, wheel and pinch zoom — they keep their time-based views (`B2-run-viewer` AC-65–AC-69, AC-93).
- 3.4 A loading indicator while a jump waits — a jump's load takes 0.10–0.14 s locally (measured 2026-12-12), and the chart keeps its bars meanwhile.
- 3.5 Closed markets longer than 4 days beside the target — rare; 6.1 says what shows.
- 3.6 The zoom factor (`B2-run-viewer` D-7) — it stays the whole period over the visible time span, so two jumps with the same bars show different factors when one spans a weekend (6.4).
- 3.7 Skipping a reload when the chart timeframe wouldn't change (was AC-14, dropped before planning; its number stays unused) (`B2-run-viewer` AC-28) — the UI would need the server's timeframe rule, which `B2-run-viewer` D-1 keeps on the server; the load after a placed jump keeps the view (`B2-run-viewer` AC-92), so it shows nothing; Later (founder, 2026-12-12). *Changed after this spec was done, by B6-one-paint AC-3 (D-1), 2026-12-13: no reload follows a landed jump; the reload changed the bars and the price range, not only nothing.*

## 4. User stories

- 4.1 As the admin, I click order rows one after another, from any zoom, and each shows its order with about 40 h of market on each side on an H4 strategy, never 20 minutes.
- 4.2 As the admin, I click an order placed at Friday's close and see Thursday and Friday on its left and Monday on its right, with no empty half.

## 5. Acceptance criteria

### Padding

- **AC-1** WHEN the admin clicks an order, signal or log row, or presses Enter on it, the run viewer shall show the row's time with a padding of 10 bars of the run's highest timeframe on each side (AC-4). (covers `B6.2`, `B2.8`, `B2.13`, `BTS-1.35`, `BTS-1.46`)
- **AC-2** WHEN the admin clicks a trade row or presses Enter on it, or ‹ or › moves the view to a trade, the run viewer shall show the trade's entry to its exit with a padding on each side of half that span, or of 10 bars of the run's highest timeframe when that is longer (AC-4). (covers `B6.2`, `B2.2`, `B2.8`, `BTS-1.35`)
- **AC-3** The run viewer shall take as the run's highest timeframe the longest of the run record's `timeframes`, or its `timeframe` when the record has no `timeframes`. (covers `B6.2`)

### Counted along the bars

- **AC-4** WHEN the run viewer places a jump's view, it shall show on each side of the target `<padding> / <t>` chart bars, within one bar, where `<t>` is the length of the chart timeframe of the bars it places on, so hours with no bars take no space. (covers `B6.2`, `BTS-1.32`)
- **AC-5** IF the target's time falls between two loaded bars more than one chart bar apart (a closed market), THEN the run viewer shall count the left padding back from the last bar before that time and the right padding on from the first bar after it. (covers `B6.2`)
- **AC-6** IF fewer than `<padding> / <t>` bars of the run lie on a side of the target, THEN the chart shall end the view at the run's first or last bar on that side. (covers `B6.2`)

### One placement

- **AC-7** WHILE the loaded range doesn't reach from 4 days before the padded target's start to 4 days after its end, or its chart timeframe is longer than a tenth of the padding, WHEN a jump starts, the run viewer shall load that range (D-4). (covers `B6.2`, `B2.4`) *Changed after this spec was done, by B6-one-paint AC-1 (D-1), 2026-12-13: a jump asks for the range its target padded in time loads as a view (one view width on each side), widened to 4 days past the padded target; it no longer reuses drawn bars.*
- **AC-8** WHILE a jump waits for its load, the chart shall keep the view and the price scale it had. (covers `B6.2`)
- **AC-9** WHEN the load a jump waits for arrives, the chart shall move the view once, to the view of AC-1 or AC-2 counted by AC-4, and turn price auto-scale on (`B2-run-viewer` AC-85); later loads keep that view by `B2-run-viewer` AC-92. (covers `B6.2`, `B2.4`) *Changed after this spec was done, by B6-one-paint AC-2, AC-3 (D-1), 2026-12-13: the jump lands on its own answer's bars only, and no load follows until the admin pans or zooms.*
- **AC-10** WHILE the loaded range reaches as far as AC-7 asks and its chart timeframe is at most a tenth of the padding, WHEN a jump starts, the chart shall move the view at once, with no load first. (covers `B6.2`) *Changed after this spec was done, by B6-one-paint AC-4, AC-5 (D-1), 2026-12-13: a jump lands at once only from a held answer to its own range, so it lands on the same bars from any view.*
- **AC-11** WHEN the admin pans, zooms with the wheel or a pinch, presses −, + or Whole run, or starts another jump while a jump waits, the run viewer shall drop the waiting jump. (covers `B6.2`) *Changed after this spec was done, by B6-table-navigation AC-27, AC-28 (D-4), 2026-12-12: a chart-bar click that selects a trade (B6-table-navigation AC-14) also drops a waiting jump; a bar click that selects no trade leaves it waiting.*
- **AC-12** IF the load a jump waits for fails, THEN the run viewer shall keep the jump waiting, so the answer to Retry in the error strip (`B2-run-viewer` AC-41) places it. (covers `B6.2`)
- **AC-13** IF a jump targets the view the chart shows, unmoved since that same jump placed it, THEN the run viewer shall neither move the view nor load. (covers `B6.2`)

### Server

- **AC-15** WHEN `./deploy.sh server` has exited 0, on the run that `./bt.sh server run strategies/margin_zone_e50/eurusd_a.json --from 2021-10-01 --to 2022-03-31` prints, a click on each order row shall show chart bars across the plot, with no empty strip wider than a tenth of its width. (covers `B6.2`, `BTS-1.35`)
- **AC-16** WHEN `./deploy.sh server` has exited 0, on the run of AC-15, clicks on order rows whose chart timeframe after the click is the same shall show the same number of chart bars, within 2. (covers `B6.2`, `BTS-1.35`)

## 6. Edge cases

- 6.1 A closed market or data gap longer than 4 days beside the target → the padding counts the loaded bars, then whole bars of the chart timeframe in time past them, so some empty space can show (3.5).
- 6.2 A trade so long that its padded view loads above the run's lowest timeframe → the padding is counted along those bars (AC-4); a later load at a finer timeframe keeps the view (`B2-run-viewer` AC-92).
- 6.3 A jump while the run's first chart load is still loading → it waits for its own load and is placed once (AC-7–AC-9). Changes `B2-run-panels` 6.11.
- 6.4 Two order rows with the same bars on each side, one with a weekend inside its view → same bar count, different zoom factor (3.6).
- 6.5 Trades with equal times (zero-length or back-to-back) → they share one view; ‹ › still visits each one (`B2-run-viewer` AC-63), and the second press doesn't move the view (AC-10).
- 6.6 A jump from Whole run (D1 bars) → D1 is longer than a tenth of the padding, so it waits for its load (AC-7) instead of placing on 3 D1 bars.
- 6.7 A DST change inside the padding → nothing special: bars are counted, not hours.
- 6.8 A run with one timeframe, M1 → the padding is 10 M1 bars, 20 minutes in all (AC-3); a run with D1 in its timeframes → 10 days on each side.
- 6.9 Auto pressed while a jump waits → it changes only the price scale, so the jump still places (AC-11 doesn't list it).
- 6.10 A row clicked on a phone → the chart scrolls into view as before (`B2-run-panels`), then AC-7–AC-10 apply.
- 6.11 ‹ or › pressed while a jump of ‹ or › waits → it counts from the waiting trade (`B2-run-viewer` AC-63), so two quick presses move two trades on (founder, 2026-12-12).

## 7. Non-functional requirements

- 7.1 Performance: a jump makes at most two chart loads: its own (AC-7) and the one that follows any view change (`B2-run-viewer` AC-28). *Changed after this spec was done, by B6-one-paint 7.1, 2026-12-13: at most one chart load per jump, none when its answer is held.*
- 7.2 Load on the terminal: none added. Chart loads read the run folder only.
- 7.3 Accessibility: Enter on a row and the ‹ › buttons keep working from the keyboard (`B2-run-panels` AC-26, AC-27).

## 8. Inputs (provenance)

- 8.1 The run record's `timeframes` and `timeframe` — [reused: `B2-run-viewer` run endpoint]
- 8.2 Chart bars by range and the AC-9 timeframe rule — [reused: `B2-run-viewer` AC-9–AC-12]
- 8.3 Trade, order, signal and log rows and their times — [reused: `B2-run-panels` tables]
- 8.4 The padding and the bar count — [deterministic: computed in the browser from 8.1–8.3]

## 9. Untrusted inputs

_None: the feature reads only times and numbers from run files the backtester wrote, through endpoints that already check them (`B2-run-viewer` 9.1)._

## 10. Decisions

- **D-1** **[P]** A jump's padding is 10 bars of the run's highest timeframe (a trade's half span when longer). Why: the chart timeframe follows the view, so padding by it narrows with every jump (1.1); the highest timeframe is the one a multi-timeframe strategy decides on in the runs there are (H4 in `margin_zone_e50`). Rejected: the chart timeframe — the bug; a fixed time span — too wide for an M1 strategy, too narrow for H4; a padding set per strategy type — more config for no known run (3.1).
- **D-2** **[P]** The padding is counted along the drawn bars, not in hours. Why: the chart puts bars side by side with no space for closed hours, so a time padding next to a weekend shows an empty half (1.2). Rejected: trading-session data (`B1-reference-data`) to skip closed hours — a second source that misses data gaps; a time padding widened by a fixed amount — still empty at holidays and gaps.
- **D-3** **[P]** A jump keeps the current view until the bars around its target have loaded, then places it once. Why: the quick fix's two-phase placement made the view and price scale jump up to three times per click (1.3); a load takes about 0.1 s locally. Rejected: placing by time first and correcting after the load — the jumping view the founder reported.
- **D-4** **[P]** A jump loads 4 days past its padded target on each side, at least. This replaces `B2-run-viewer` D-1's "one visible width either side of the view" for the load of a jump only. Why: the padding can only be counted along bars that are loaded, and a weekend or a holiday beside the target needs up to 4 days more. Rejected: one visible width — a 20-minute view loads 1 hour, all inside the weekend. *Replaced by B6-one-paint D-1, 2026-12-13.*
- **D-5** **[P]** The chart component (`RunChart`) owns a jump's placement: it takes the target and the padding, places the view once the bars that AC-7 asks for are drawn, keeps it through later loads and drops it on the admin's own pan or zoom. Why: it already tells the admin's view changes from its own and restores the view after each load (`B2-run-viewer` AC-92). Rejected: the page waiting for the load with its own flag — the quick fix; a second place that has to tell programmatic view changes from the admin's.

## 11. Open questions

_None._
