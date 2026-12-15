# Fixes 2026-12-15: a live run's start, its first minutes, and the Stop dialog

- Status: draft
- Stage: — (a bug-fix spec has no stage item, `backtester/main-spec` 8.9). Fixes `bugs_2026-12-15.md` 1.1, 1.2, 1.3, 1.4, and the issues like them found in analysis.
- Supersedes: —

## 1. Problem and motivation

- 1.1 The founder (the only user, acting as admin) found three faults on 2026-12-15 on the local target while starting and stopping live runs from the web UI (`bugs/bugs_2026-12-15.md`); a fourth came out of their analysis. The done B3 specs already require the right behaviour; the code misses it.
- 1.2 Start live run opens "No run with this ID" (bug 1.1). The start answers 201 once the `live` service has taken the run (`B3-live-launcher` AC-17), about 0.3 s before the live process writes the run's folder, so the link it returns 404s and the viewer treats that as final. `B3-live-runner` D-1 says the run is stored and listed from its start. A run the live process refuses before writing its folder (config, broker profile or history refused) is worse: the start answered 201, the link never opens, and the run appears nowhere on Runs, since its folder and index row are never written.
- 1.3 A running run answers 500 until the first bar of its lowest timeframe closes (bug 1.2): the record holds null `bars.first_utc` and `last_utc` and empty `metrics`, which the run endpoint's answer model rejects. An H1 strategy's page would fail for up to an hour, against `B3-live-runner` AC-43. In the same state `GET /api/v1/runs/{run_id}/chart` with no range answers 422 (`bad range`). Every other endpoint the viewer calls answers 200 (checked 2026-12-15).
- 1.4 On run `01M9VS5D8CNP4S0KEQY4RMG5BS`, which had bars, the chart request answered 422 once per new M1 bar (02:41:02Z, 02:42:01Z), then 200 30 ms later. Cause not confirmed; that run's stored bars begin before its start (1.6), the likely trigger.
- 1.5 The Stop… dialog of a live run is wider than its box (bug 1.3): Stop holds its note inside the button, and the footer row overflows the dialog. The canvas draws the choices' notes in the dialog's body (`backtester/web/design/canvas/RunViewerLive.dc.html`).
- 1.6 A live run can trade the bars between its warm-up history's end and its start (bug 1.4). Run `01M9VS5D8CNP4S0KEQY4RMG5BS` (`xauusd_a`) got warm-up history only up to 25 hours before its start; its first poll then ran every step of those 25 hours with trading on and stored their bars. No order was sent only because the strategy gave no signal. This breaks `B3-live-runner` AC-10 and D-5, and a live order on an hours-old signal would land on the demo account.

## 2. Goals

- 2.1 The link a start returns always opens the run.
- 2.2 Every run a start created ends up on Runs, `running` or `failed` with its reason, never nowhere.
- 2.3 A running run with no bar yet opens in the API and the viewer, and turns into the normal view on its own when its first bar arrives.
- 2.4 A live or signal run never trades, and never stores, a step that closed at or before its start.
- 2.5 The Stop… dialog fits its box, as the canvas draws it.
- 2.6 Changes items of done specs, each through a `docs/README.md` 5.4 note written by `implement`: `B3-live-launcher` AC-17 (201 once the page exists, AC-1), AC-24 (a still-starting answer, AC-3); `B3-live-runner` AC-1 (`bt live start` prints the link once the page exists, AC-5).

## 3. Non-goals

- 3.1 Runs already stored with bars before their start (run `01M9VS5D8CNP4S0KEQY4RMG5BS`) — run folders are never rewritten (`B1-run-store` D-1); they keep their bars.
- 3.2 Showing runs that are still starting on Runs (a `Starting…` row in Live now) — AC-6 makes every refused start visible as a failed run, which leaves only a slow start unlisted, and that shows within the wait of AC-1 in nearly every case (founder, 2026-12-15).
- 3.3 Logging query strings in the API's request log — it would have pinned 1.4 at once, but it is a logging change of its own.
- 3.4 Why the terminal's current-month history ended 25 hours early for XAUUSD — the fix (AC-15) holds whatever the history reaches; the cause is worth an `INSIGHTS.md` entry once confirmed.

## 4. User stories

_None._

## 5. Acceptance criteria

### Start: the link opens (bug 1.1)

- **AC-1** WHEN the start endpoint creates a run and the `live` service takes it (`B3-live-launcher` AC-17), the API shall answer 201 with its `run_id` and `link` only once `GET /api/v1/runs/{run_id}` answers 200 for it, waiting up to 60 s after the take (D-1). (covers bug 1.1, `B3-live-launcher` AC-17, AC-19, `B3-live-runner` D-1)
- **AC-2** WHEN the UI opens the link of a 201 start answer at once (`B3-live-launcher` AC-19), the run viewer shall show the run, never the not-found page. (covers bug 1.1, `B3-live-launcher` AC-19)
- **AC-3** IF the run's page does not exist 60 s after the take, THEN the API shall answer 202 with the `run_id`, `link` null and a `detail` saying the run is still starting and will appear in Runs → Live now when it opens; the run shall go on starting (D-1). (covers bug 1.1)
- **AC-4** WHEN the start answers 202, the dialog shall close, the summary panel shall show the `detail` with the run ID, the form shall keep its values, and no page shall open, as `B3-live-launcher` AC-24 does for an error. (covers bug 1.1, `B3-live-launcher` AC-24)
- **AC-5** WHEN `bt live start` creates a run, it shall print the run ID and link and exit 0 once the run's page exists (AC-1), or print the run ID and AC-3's note and exit 0 after AC-3's wait. (covers bug 1.1, `B3-live-runner` AC-1)
- **AC-6** IF the live process refuses a run before writing its folder (its config, broker profile or history refused), THEN the run shall end `failed` with a run folder and index row holding that error, so it shows in History as `✕ Failed`, its page opens with the error strip of `B3-live-view` AC-15, and its `live_run.status` `failed` event's `link` opens it (`B3-live-runner` AC-48, D-1). (covers bug 1.1, `B3-live-runner` D-1)
- **AC-7** IF the refusal of AC-6 comes within AC-1's wait, THEN the start endpoint shall answer 422 with a `detail` holding the run ID and the error, the UI shall show it as `B3-live-launcher` AC-24 says, and `bt live start` shall print it and exit 1. (covers bug 1.1, `B3-live-launcher` AC-24)
- **AC-8** IF the `live` service has not taken the run within 30 s, THEN the start shall answer as `B3-live-launcher` AC-23 and `B3-live-runner` AC-8 say, unchanged. (covers bug 1.1)

### A running run with no bar yet (bug 1.2)

- **AC-9** WHILE a live or signal run has stored no bar, `GET /api/v1/runs/{run_id}` shall answer 200 with `record.bars` `count` 0, `first_utc` and `last_utc` null, and the metrics of no trades: `trades` 0, `wins` 0, `win_rate` null, `net_points` 0, `net_usd` 0, `starting_balance` and `final_balance` the run's balance, `max_drawdown_points` 0 and `max_drawdown_usd` 0. (covers bug 1.2, `B3-live-runner` AC-43)
- **AC-10** WHILE a live or signal run has stored no bar, `GET /api/v1/runs/{run_id}/chart` with no range shall answer 200 with the run's lowest timeframe, no bars and no element values. (covers bug 1.2)
- **AC-11** WHILE a live or signal run has stored no bar, `GET /api/v1/runs/{run_id}/summary`, `/equity`, `/trades`, `/orders`, `/signals`, `/log`, `/drift`, `/stream` and `GET /api/v1/runs` shall answer it with 200, as they do on 2026-12-15. (covers bug 1.2)
- **AC-12** WHILE the run viewer shows a running live or signal run with no bar, it shall show the chart area as the Empty state of `DESIGN.md` (States), with a title saying it waits for the first bar and a line saying bars appear when the first bar after the start closes; the chart's header controls disabled; the key stats of `B3-live-view` AC-18 and AC-19 at zero, with `—` where a stat has no value; and each table's empty state. (covers bug 1.2, `B3-live-view` AC-18, AC-19)
- **AC-13** WHEN the first bar of such a run arrives, the run viewer shall show within 5 s, with no reload, what `B3-live-view` AC-1 says a reload would show. (covers bug 1.2, `B3-live-view` AC-1)
- **AC-14** WHILE the run viewer shows a `failed` or `stopped` live or signal run with no bar, it shall show the chart area's Empty state with a title saying the run has no bars and a line saying it ended before its first bar closed, below the strip of `B3-live-view` AC-15 for a failed run. (covers bug 1.1, bug 1.2)

### No trading before the start (bug 1.4)

- **AC-15** WHEN a live or signal run starts, every step that closes at or before its start shall reach the strategy, in order, before the first step after the start, with no order recorded or sent to MT5 and no bar, element value or untraded range stored for it, whatever time the warm-up history ends at (`B3-live-runner` AC-10, D-5). (covers bug 1.4, `B3-live-runner` AC-10, AC-11)

### Updates make no failed request (like bug 1.2)

- **AC-16** WHILE the run viewer shows a running live or signal run, WHEN it shows an update of `B3-live-view` AC-1, every request it makes for that update shall be answered with a 2xx status. (covers bug 1.2 "Not the same state", `B3-live-view` AC-1)

### Stop dialog (bug 1.3)

- **AC-17** WHEN the admin presses Stop… on a live run, the dialog of `B3-live-launcher` AC-27 shall name Stop and Stop and close all in its body, each with what it does (Stop: open positions stay on the demo account with their stop loss and take profit; Stop and close all: also closes this run's open positions at market, other runs' positions untouched), and show Cancel, Stop and Stop and close all as buttons of one line of text each. (covers bug 1.3, `B3-live-launcher` AC-27)
- **AC-18** WHILE the Stop… dialog is open, at any viewport width from 320 px **[P]**, every element of the dialog shall lie inside the dialog's box, its buttons in one row on desktop and stacked on phones (`DESIGN.md` Dialogs, Buttons). (covers bug 1.3, `B3-live-launcher` AC-27)

### Language

- **AC-19** The texts of AC-3, AC-12, AC-14 and AC-17 shall show in English and Russian by the language switch (`B3-live-view` AC-25). (covers `B2.12`)

## 6. Edge cases

- 6.1 The live process dies before writing the folder (MT5 not answering) → the run stays `running` and its process is started again (`B3-live-runner` AC-35); it appears in Live now once it opens. Start answers 201 if that happens within the wait, else 202 (AC-3).
- 6.2 A stop requested while the run has no folder yet → not possible from the UI: Stop… is on the run's page and its Live now row, which exist only with the folder.
- 6.3 The warm-up history reaches the start (the usual case, run `01M9VS1R2NBQ2AB2MX64DWJG0S`) → AC-15 changes nothing.
- 6.4 A run started exactly on a bar close → that step is warm-up (`backtester/INSIGHTS.md`, 2026-12-15 entry), as AC-15 says.
- 6.5 A signal run → AC-1–AC-16 apply as to a live run; its Stop… dialog offers Cancel and Stop only (`B3-live-launcher` AC-27), with Stop's note in the body.
- 6.6 Two starts of the same config a second apart → two runs, as today; `B3-live-launcher` AC-16 keeps one confirmation to one run.

## 7. Non-functional requirements

- 7.1 Regression tests (founder, 2026-12-15): a start followed at once by opening its link, in the API and through the launcher in the viewer; a running run with no bar opened in the API (every endpoint of AC-9–AC-11) and in the viewer; a live run whose warm-up history ends before its start; the Stop… dialog's boxes at a desktop and a 390 px phone width.
- 7.2 Languages: every new text is in English and Russian.

## 8. Inputs (provenance)

- 8.1 Bug reports and their analysis — [reused: `docs/specs/backtester/bugs/bugs_2026-12-15.md` 1.1–1.4]
- 8.2 The start endpoint, the take and its 30 s limit — [reused: `B3-live-launcher` AC-17, AC-19, AC-23, AC-24; `B3-live-runner` AC-1, AC-8]
- 8.3 The run folder, index row and `live_run.status` event of a live run — [reused: `B3-live-runner` D-1, AC-33, AC-48]
- 8.4 The viewer's updates, status, key stats and failed strip — [reused: `B3-live-view` AC-1, AC-15, AC-18, AC-19]
- 8.5 The warm-up and its steps — [reused: `B3-live-runner` AC-10, AC-11, D-5]
- 8.6 The Stop… dialog as designed — [reused: `B3-live-launcher` AC-27; `backtester/web/design/canvas/RunViewerLive.dc.html`; `backtester/web/DESIGN.md` Dialogs, Buttons, States]
- 8.7 M1 bars of the warm-up and each poll — [external: MT5 through the bridge, as today; this spec adds no request]

## 9. Untrusted inputs

- 9.1 The error of a run refused while starting, shown in the start answer, the run's page and its event — built by `backtester` from config values and MT5 answers; escaped of control characters as the start endpoint does today, and shown as plain text.

## 10. Decisions

- **D-1** The start answers 201 only once the run's page exists, waiting up to 60 s after the take; past that it answers 202 "still starting" and the run goes on (founder, 2026-12-15). Why: the link must open for any caller, not only the viewer; a warm start opens in about 0.6 s, but a cold cache fetches up to 4 months of M1 from MT5 first, unmeasured. Stopping a slow run would fail the first start on a cold cache. Rejected: the viewer retrying a 404 after a start — the link would stay invalid for any other caller; stopping the run after the wait — fails a start that would have worked, for no safety gain, since a run sends no order before its first step after the start; a 30 s budget for the take and the page together (founder's first proposal) — the cold-cache case.
- **D-2** A run refused before its folder exists still gets a folder: a `failed` run with its error and no bars, listed in History (founder, 2026-12-15). Why: without it, a run the start accepted can vanish with no trace in the UI (the founder's concern with D-1's 202), and `B3-live-runner` D-1 says a run is stored from its start. Rejected: a `Starting…` row in Live now — a new row state and a design change, for a case D-2 already covers.

## 11. Open questions

_None._
