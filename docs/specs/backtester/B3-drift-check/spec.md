# B3: Drift check: replay a live or signal run through the backtester and compare trade by trade

- Status: done
- Stage: `B3.10` — Done when: "a strategy started from the UI trades on demo for a week unattended and its live view matches its log; a signal run's signals for that week match a backtest over the same week."
- Supersedes: —
- Changed later: B1-independent-positions (2026-12-17, after this spec was done): AC-26
- Changed later: B5-trade-breakdown (2026-12-22, after this spec was done): AC-1

## 1. Problem and motivation

- 1.1 BTS-1.3 asks whether historical results hold in today's market. A live run trades on the demo account with MT5's real fills, spread, commission and swap, but nothing compares what it did with what a backtest of the same strategy over the same bars gives. The admin cannot tell execution costs, missed entries and outages apart from the strategy's own results (B3.10).
- 1.2 The stage's "Done when" needs a signal run's week to match a backtest over that week. `B3-live-runner` AC-24 promises it, but nothing shows it for a real run.
- 1.3 A live run's record holds no Costs (`B3-live-launcher` D-8), and MT5 publishes no commission rate: no symbol property holds it (`docs/guides/data-sources.md` 6.3). Only the deals of the run's trades show what the broker charged (`B3-live-runner` AC-20).
- 1.4 User: the admin (the founder), in the run viewer, on desktop or phone (BTS-1.43).

## 2. Goals

- 2.1 From a live or signal run's viewer, start a replay: a backtest of the same strategy, config, account and bars over the run's period, warmed up as the run was.
- 2.2 See in a Drift tab each live trade beside its replay trade, with entry and exit slippage, extra costs and the net difference, and each trade only one side made, with the reason.
- 2.3 See in one summary how much of the net difference comes from fills and costs, missed trades and extra trades.
- 2.4 A signal run with no restart shows no drift, which checks the stage's "Done when".

## 3. Non-goals

- 3.1 MCP tools and a `bt` command for the drift check — Later; the assistant reads the replay as any backtest run (D-5).
- 3.2 A check that runs on its own (when a run ends, daily) — Later; the admin starts each check.
- 3.3 Comparing strategy signals (the Signals table) — Later; trades and the orders behind them carry the drift B3.10 names.
- 3.4 The replay's trades as markers on the live run's chart — Later; the replay opens in its own viewer from its link.
- 3.5 Changing anything but Costs for a replay (parameters, account, period, cut-off) — a different backtest; Rerun does that (`B4-launcher`).
- 3.6 Replays of backtests — a backtest has no live fills to compare with.
- 3.7 The Drift tab updating on its own while the run runs — it shows the newest replay up to that replay's cut-off; Check again extends it.
- 3.8 A canvas round — the tab follows the Tabs and Tables rules of `DESIGN.md`; `implement` records it there (D-6).

## 4. User stories

- 4.1 As the admin, after a week of `margin_zone_e50/eurusd_c` live, I open the Drift tab, press Check drift, keep the commission the dialog took from the run's trades, start the replay, and read that the live run made 6 trades and the replay 7: one missed (`run down`, during Tuesday's deploy), entries 3 points worse on average, net 41 USD below the replay.
- 4.2 As the admin, I check a signal run of the same week and see every trade paired with no slippage and a net difference of 0.

## 5. Acceptance criteria

### The Drift tab (B3.10)

- **AC-1** WHEN `/runs/<run_id>` opens a live or signal run, the run viewer shall show the tabs Trades · Orders · Signals · Log · Drift · Run details; a backtest's viewer shall show no Drift tab. (covers `B3.10`) *Changed after this spec was done, by B5-trade-breakdown AC-14, 2026-12-22: the tabs are Trades · Orders · Signals · Log · Breakdown · Drift · Run details.*
- **AC-2** WHILE the run has no replay, the Drift tab shall say that no drift check has been run and what one does (replays the run's period as a backtest and compares trade by trade). (covers `B3.10`)
- **AC-3** WHILE writes are allowed (`GET /api/v1/access`) and the run has stored a bar after its start, the Drift tab shall show a `Check drift` button, or `Check again` once the run has a replay, whether the run is running or ended. (covers `B3.10`)
- **AC-4** WHILE the run has stored no bar after its start, the Drift tab shall show the button of AC-3 disabled, with a note that there is nothing to compare yet. (covers `B3.10`)
- **AC-5** WHERE writes are not allowed, the Drift tab shall show the newest replay's comparison and no button. (covers `B3.10`, `BTS-1.11`)

### Starting a replay (D-1, D-4)

- **AC-6** WHEN the admin presses the button of AC-3 on a live run, the UI shall open a dialog with a line naming the strategy, its version and the period the replay covers (the run's start to the end of its last stored bar), the Costs fields of Launch (spread, minimum spread, commission per lot, slippage) with their choices, ranges and checks (`B4-launcher` AC-8), and Cancel and Start replay, Start replay disabled while a field is wrong. (covers `B3.10`)
- **AC-7** WHEN the dialog of AC-6 opens on a run with a replay, its fields shall hold the newest replay's Costs; on a run with none, spread `bar`, minimum spread 0, slippage 0, and commission per lot of AC-8. (covers `B3.10`)
- **AC-8** The commission per lot the dialog offers shall be the sum of the commission of the run's closed trades as a positive USD amount, divided by twice the sum of their volume in lots (each lot is filled once in and once out, `B1-costs-margin` AC-6), rounded to cents, or 0 while the run has no closed trade; the dialog shall say the value comes from the run's trades. (covers `B3.10`)
- **AC-9** WHEN the admin presses the button of AC-3 on a signal run, the UI shall start the replay with the run's own Costs and open no dialog (D-4). (covers `B3.10`)
- **AC-10** WHEN a replay is started, `backtester` shall store a historical job (`B4-jobs`) whose run is the replay of AC-12–AC-14, and the Drift tab shall show the job's status (queued or running) and a link to its job page, with the button of AC-3 disabled until the job ends. (covers `B3.10`)
- **AC-11** IF the replay's job ends `failed` or `cancelled`, THEN the Drift tab shall show its status and `error`, the newest earlier replay's comparison if there is one, and the button of AC-3 enabled. (covers `B3.10`)

### The replay (D-1, D-2)

- **AC-12** The replay shall run the run's config (for a live run with the dialog's Costs, for a signal run with its own) and account (balance, leverage) from the run's warm-up start, giving the strategy every step from there, and record orders, fills, trades and chart elements only from the first step at or after the run's start up to the cut-off: the end of the last bar of the run's lowest timeframe that the run had stored when the replay was started (D-1). (covers `B3.10`, `BTS-1.3`)
- **AC-13** The replay shall place and fill orders at every step from the run's start to the cut-off, including the steps the run caught up after a restart with no order (`B3-live-runner` AC-36) (D-1). (covers `B3.10`)
- **AC-14** WHEN a signal run that never resumed after a restart is replayed with its own Costs, the replay shall record the same trades as the run up to the cut-off, with the same direction, entry and exit times and prices, volume, commission, swap and net P&L, as `B3-live-runner` AC-24 says. (covers `B3.10`, `BTS-1.3`)
- **AC-15** IF the strategy type's version today differs from the one the run recorded, THEN the API shall refuse the replay with 422 and a `detail` naming both versions, and store no job. (covers `B3.10`)
- **AC-16** IF a replay of the run is queued or running, THEN a second start shall be answered with that replay's job, and no job shall be stored. (covers `B3.10`)
- **AC-17** WHEN a replay is started with the same Costs and cut-off as an earlier stored replay of the run, its job shall end `done` with that replay's run and `reused` true (`B4-jobs` AC-29, D-7). (covers `B3.10`, `B4.8`)

### The replay as a run (D-2)

- **AC-18** WHEN a replay's job ends `done`, its run shall be a stored backtest (`mode` `backtest`) with its own run ID and link, under the run's strategy type and name, its period from the run's start to the cut-off, listed and opened as any backtest, its record naming the run it replays. (covers `B3.10`)
- **AC-19** The tier counts of `GET /api/v1/strategies` and `bt tiers` shall not count replays. (covers `B3.10`, `BTS-1.20`)
- **AC-20** The `backtest` of a `trade_signal` or `strategy_signal` event (`B3-live-events` AC-19) shall never be a replay. (covers `B3.10`)
- **AC-21** WHEN a backtest is requested that is not a replay, `backtester` shall never answer it with a replay's run (`B4.8`). (covers `B3.10`, `B4.8`)
- **AC-22** WHEN the Run details tab opens on a replay, the block of `run-origin-2026-12-13` AC-6 shall be headed `Replay of <run_id>`, linking the replayed run, and list one line per leaf key whose value differs between the replayed run's recorded config and the replay's, or say that none differs. (covers `B3.10`)

### Pairing (D-3)

- **AC-23** The comparison shall pair a trade of the run with a trade of the replay when both have the same direction and the orders of their first entry fills were placed at the same step with the same side and order type; each trade shall be in at most one pair, and where several could pair, the earliest entry fills pair first. (covers `B3.10`, `BTS-1.3`)
- **AC-24** The comparison shall call a replay trade with no pair `missed` and a run trade with no pair `extra`, each with one reason, looking at the other side's orders placed at the step of the trade's entry order with the same side and type: `rejected` when one was rejected, `not filled` when one was cancelled, expired or still pending at the cut-off, `run down` when there is none and the step lies in a span the run caught up with no order (`B3-live-events` AC-8), and `no order` otherwise. (covers `B3.10`, `BTS-1.3`)
- **AC-25** The comparison shall give for each pair entry slippage and exit slippage in points, positive when the run's price was worse for its direction than the replay's (for a long, a higher entry or a lower exit); extra costs in USD, the run's commission plus swap paid minus the replay's, positive when the run paid more; and net difference in USD, the run's net P&L (profit plus commission and swap) minus the replay's. (covers `B3.10`, `BTS-1.3`)
- **AC-26** IF the run holds an open position at the cut-off, or the replay's trade closes at its end of run, THEN the comparison shall pair or leave it unpaired by its entry as AC-23 and AC-24 say, show its exit as `open`, and leave it out of every P&L sum and exit slippage average of AC-27. (covers `B3.10`) *Changed after this spec was done, by B1-independent-positions AC-45, 2026-12-17: in `hedging` mode each position open at the cut-off is treated so.*

### The comparison (B3.10, BTS-1.3)

- **AC-27** WHILE the run has a replay that ended `done`, the Drift tab shall show for the newest one: the cut-off (local time), the replay's link, the Costs it used and when it was started; then the run's and the replay's trade counts, the number paired, missed and extra, and the count per reason; the run's net P&L, the replay's and their difference; that difference split into paired trades (the sum of their net differences), missed trades (minus the replay's net of them) and extra trades (the run's net of them); and over paired trades the average entry and exit slippage in points and the sum of extra costs. (covers `B3.10`, `BTS-1.3`)
- **AC-28** The parts of AC-27 shall add up to the net difference within 0.01 USD for every run and replay. (covers `B3.10`)
- **AC-29** The Drift tab shall show under the summary one row per pair, missed and extra trade, newest entry first (the run's entry, else the replay's), each with: result (`Paired`, `Missed · <reason>` or `Extra · <reason>`), side, the run's and the replay's entry time and price, entry slippage, the run's and the replay's exit time, price and exit reason, exit slippage, the run's and the replay's volume, extra costs, the run's and the replay's net P&L, and net difference; a value the row's result has no side for shall read `—`. (covers `B3.10`, `BTS-1.3`)
- **AC-30** WHEN the admin clicks a row of AC-29 or presses Enter on it, the run viewer shall move the chart to the row's entry time as a Trades row does (`B6-chart-jumps` AC-1). (covers `B3.10`)
- **AC-31** WHILE neither the run nor the replay has a trade up to the cut-off, the Drift tab shall show the header of AC-27 and one line saying neither side traded, and no table. (covers `B3.10`)
- **AC-32** The Drift tab shall format prices in the instrument's digits, slippage per trade in signed whole points and its averages in signed points with one decimal, USD signed with cents, volume in lots with two decimals, and times in the browser's local zone, each sign paired with `+` or `−` and never colour alone (`DESIGN.md` Do's). (covers `B3.10`)
- **AC-33** WHILE the viewport is narrower than 768 px, the Drift tab shall show the summary of AC-27 and each row of AC-29 as a two-line row: result, side and net difference, then entry and exit slippage and the entry time. (covers `B3.10`, `BTS-1.43`)
- **AC-34** The Drift tab and the dialog of AC-6 shall show every label, line and button this spec adds in English and Russian by the language switch; values, keys and API `detail` texts stay as they come. (covers `B3.10`, `B2.12`)

### Server

- **AC-35** WHEN `./deploy.sh server` has exited 0 and a signal run of `strategies/sample_ma_cross/eurusd_m1.json` that never resumed after a restart has at least one closed trade, Check drift in its viewer over HTTPS shall give within 5 min **[P]** a replay whose comparison shows every trade `Paired` and a net difference of 0.00 USD. (covers `B3.10`, `BTS-1.3`, `ARCH-2.5`)

## 6. Edge cases

- 6.1 A running run checked twice an hour apart → two replays, the second with the later cut-off; the tab shows the newest (AC-27).
- 6.2 An ended run checked twice with the same Costs → the second job reuses the first replay (AC-17).
- 6.3 The run missed an entry while down for a deploy, then its strategy diverged (no position, so it entered again later) → one `Missed · run down` and later `Extra · no order` rows; the summary splits their net (AC-24, AC-27).
- 6.4 MT5 refused a market order (margin) → `Missed · rejected` (AC-24).
- 6.5 A limit order touched by an M1 bar's low but not filled on MT5 → `Missed · not filled`; the reverse → `Extra · not filled` (AC-24).
- 6.6 A run stopped with `--keep-positions` → its left position is open at the cut-off: entry compared, exit `open` (AC-26).
- 6.7 A position closed by hand on MT5 → a trade of the run with exit reason as recorded; paired by entry, its exit slippage shows the difference (AC-25).
- 6.8 Scale-ins → a trade is the position until flat (`B1-execution`); pairing looks at its first entry fill only, the volumes column shows the rest (AC-23, AC-29).
- 6.9 Different volumes in a pair (the run sized from a different P&L) → paired; both volumes shown, net difference includes the size (AC-29).
- 6.10 A live run stored before `B3-live-launcher` D-8, its record holding Costs → the dialog still offers AC-7's values; the replay uses what the admin starts it with.
- 6.11 A signal run that resumed after a restart → its catch-up steps have no orders but the replay trades there: `Missed · run down` rows (AC-13, AC-24).
- 6.12 The strategy type changed its version since the run started (a deploy, then the run failed on resume) → refused with 422 (AC-15).
- 6.13 The replay is too large for the job limits or times out → the job fails as any job (`B4-jobs`); AC-11 shows it.
- 6.14 Warm-up bars MT5 no longer serves → the replay reads what the cache and MT5 have, as the run did (`B3-live-runner` 6.2), and never fails on a short warm-up history; a replay that fails otherwise shows as AC-11 says (D-1).
- 6.15 The replayed run is deleted → its replays stay as backtests; a replay's Run details names the run with no link (AC-22).
- 6.16 A replay's job ends → `agents` gets its `job.finished` event as for any job, requester `admin`.
- 6.17 Commission charged only on entry by the broker → AC-8's per-lot value is half the entry rate; the admin edits it in the dialog.

## 7. Non-functional requirements

- 7.1 Load on the terminal: a replay reads only the bars the cache lacks, as any backtest (ARCH-3.6); the comparison and the dialog's commission read only stored runs.
- 7.2 Performance: the comparison answers within 2 s **[P]** for a run and a replay of up to 1,000 trades each.
- 7.3 Memory: the comparison keeps `api` within its 300 MiB budget (`B0-deploy-skeleton` 7.5).
- 7.4 Safety: a replay is a historical job on the simulated broker; it sends nothing to MT5 that places, changes or closes an order.
- 7.5 Accessibility: the dialog traps focus and is reachable by keyboard; results and signs read by text, not colour alone.

## 8. Inputs (provenance)

- 8.1 The run's record (config, account, warm-up start, start, strategy version, Costs if any) — [reused: `B3-live-runner` AC-46, run folder]
- 8.2 The run's trades, orders and resume log rows — [reused: `B3-live-runner`, `B3-live-events` AC-8, run folder]
- 8.3 M1 bars of the warm-up and the run's period — [reused: `B1-market-data`, the Parquet cache]
- 8.4 Bars of months the cache lacks — [external: MT5 via the bridge, the bars the cache lacks, once per replay]
- 8.5 Job queue, limits, reuse and job page — [reused: `B4-jobs`, `B4-launcher`]
- 8.6 The engine's warm-up steps — [reused: `B3-live-runner` D-5, `B1-strategy-sdk`]
- 8.7 Costs fields, their ranges and checks — [reused: `B1-costs-margin`, `B4-launcher` AC-8]
- 8.8 The comparison — [deterministic: the run's and the replay's run folders]
- 8.9 Run details block — [reused: `run-origin-2026-12-13` AC-6]
- 8.10 UI rules — [reused: `backtester/web/DESIGN.md` Tabs, Tables, Dialogs]

## 9. Untrusted inputs

- 9.1 Dialog Costs values — validated by the Costs schema and ranges as `B4-launcher` 9.1 validates a job's; never run.
- 9.2 Run IDs in paths — checked against the run ID format before any read, as every run endpoint does.
- 9.3 MT5 texts in the run's orders and trades (rejection reasons, exit reasons) — shown as text, escaped as every table cell is; data, never instructions.

## 10. Decisions

- **D-1** A replay runs the engine on the run's config and account from its warm-up start, trading from its start to the cut-off, over the M1 bars a backtest reads, and trades through the spans the run was down. Its cut-off is the end of the last bar of the run's lowest timeframe that the run had stored (the run's period end, which its viewer shows), and its warm-up reads what the cache and MT5 have, a short history included, as the run's did (`B3-live-runner` 6.2) (founder, 2026-12-15). Why: the warm-up rebuilds the strategy state the run had (`B3-live-runner` D-5), so a difference comes from execution, outages or a diverged state, never from a cold start; trading through outages measures what downtime cost against the backtest BTS-1.3 compares with. Rejected: a plain rerun from the run's start — the strategy starts cold and its first decisions differ; dropping orders in the run's down spans — hides what the outages cost; the run's stored bars — they are of its lowest timeframe, not M1, when that is above M1; the last closed M1 bar the run stored as the cut-off — a run stores only its own timeframes, so a run above M1 (`sample_ma_cross/eurusd_h1`) has none; failing on a short warm-up history — a run whose warm-up start is before the broker's history could never be replayed, and AC-14 could not hold.
- **D-2** A replay is a stored backtest run made by a historical job on the `worker`, its record naming the run it replays; the comparison is computed on read from both runs' folders, and nothing is added to the replayed run's folder. Replays are listed as backtests but never counted in tiers, never used as a strategy's newest backtest for signal events and never returned for a request that is not a replay. This changes `B1-run-store` AC-37, `B4-api` AC-1, `B3-live-events` AC-19 (D-6), `run-origin-2026-12-13` AC-2, AC-6 and `B2-run-panels` AC-20; BTS-1.20 says all distinct completed historical runs count. Why: a live run's folder never changes after it ends (`B3-live-runner` D-1); a stored replay opens from a link with its chart, trades and Run details; a replay covers a run's short period on demand, so counting it would inflate tiers and offer a week's backtest as the strategy's latest. Rejected: storing the comparison — derived data that goes stale with a new replay; a replay held only in the job — no viewer for its trades.
- **D-3** **[P]** Trades pair by direction and the step, side and type of the orders of their first entry fills; an unpaired trade is `missed` (replay only) or `extra` (run only) with a reason from the other side's orders at that step (`rejected`, `not filled`, `run down`, `no order`). Slippage is positive when the run was worse; net difference is the run's minus the replay's. Why: both sides place an order at the step the strategy decided, while fill times differ by seconds or bars; the reasons name the common causes from data the run already stores. Rejected: pairing by entry time within a window — a pending order fills at different bars on each side; pairing by trade number — one missed trade shifts every pair after it.
- **D-4** A replay of a live run takes Costs from a dialog: the Costs fields of Launch, starting with the newest replay's Costs or else spread `bar`, minimum spread and slippage 0, and the commission per lot the run's trades paid. A signal run's replay uses the run's own Costs with no dialog (founder, 2026-12-15). Why: a live run paid MT5's real costs and holds none (`B3-live-launcher` D-8), and MT5 gives no commission rate, only the deals' commission (1.3); with commission matched, the drift shows fills, swap and missed or extra trades; a signal run filled with its own Costs, so any other value breaks AC-14. Rejected: always the bar Costs of `B3-live-launcher` D-9 — every live run's drift would show the commission the replay left out; a Replay mode of the Launch form — a third form mode for four fields; editing a signal run's Costs — its zero-drift check would no longer hold.
- **D-5** **[P]** Starting a replay and reading the comparison are `api` endpoints for the web UI, outside the v1 contract and MCP, as starting a live run (`B3-live-launcher` D-1); there is no `bt` command. The replay itself is a backtest run any caller reads. Why: the founder checks drift in the viewer; a contract can be added once `agents` needs it. Rejected: a `replay_of` field on `POST /api/v1/jobs` — a v1 contract change with no consumer yet; an MCP tool now — no need yet.
- **D-6** **[P]** No canvas round: the Drift tab and the dialog follow `DESIGN.md` (Tabs, Tables, Dialogs, number formats); `implement` adds them to `DESIGN.md` and removes the drift check from its Known Gaps. Why: the tab is a summary and a table in shapes the design already has. Rejected: a canvas round first — a design session for shapes the canvas already has.
- **D-7** A replay's `data_snapshot` entry for an M1 month not yet ended when the replay runs covers only the bars up to its cut-off, so two replays of a run with the same Costs and cut-off get the same `record_sha256` while that month runs, and AC-17's reuse works through `B4-jobs` AC-29 unchanged (founder, 2026-12-15). Why: a month not yet ended is fetched from MT5 on every run, and its entry over every fetched bar changes as bars arrive, so a second check in the same month would recompute instead of reusing. Rejected: a separate reuse key for replays (run, Costs, cut-off and versions) — a second reuse path beside `B4-jobs` AC-29.

## 11. Open questions

_None._
