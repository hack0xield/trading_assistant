# B3: Live runner: live and signal runs on the demo account, several at once, surviving restarts

- Status: done
- Stage: `B3.1`, `B3.2`, `B3.3`, `B3.5` — Done when: "a strategy started from the UI trades on demo for a week unattended and its live view matches its log; a signal run's signals for that week match a backtest over the same week."
- Supersedes: `B1-run-store` D-1, in part (by D-1: a live or signal run's folder grows while it runs)
- Changed later: B3-live-events (2026-12-14, after this spec was done): AC-21
- Changed later: B3-live-view (2026-12-14, after this spec was done): 3.1, 3.6
- Changed later: B3-live-launcher (2026-12-15, after this spec was done): AC-2
- Changed later: live-start-2026-12-15 (2026-12-15, after this spec was done): AC-1
- Changed later: B1-independent-positions (2026-12-17, after this spec was done): AC-16, AC-17, AC-18

## 1. Problem and motivation

- 1.1 The founder validates strategies on history only. BTS-1.3 asks whether historical results hold in today's market, on the demo account with no real money, and BTS-1.5 needs validated strategies watching live prices for pattern alerts. Nothing runs a strategy on live bars today: the engine runs only historical runs on the simulated broker, and the bridge can only open and close market positions (`B0-mt5-bridge` 3.8).
- 1.2 Live runs are long and unattended (a week in the stage's "Done when"). A deploy, a host reboot or an MT5 outage must not lose a run, double its orders or act late on old bars (B3.5). Several strategies share the single demo account (ARCH-3.8), so each must touch only its own orders.
- 1.3 This spec builds the runner and its CLI. Starting and stopping from the UI, the live view, rejects and reconnects, the live log and trade signals come in the later B3 specs (`backtester/main-spec` 8.5).

## 2. Goals

- 2.1 The same strategy class and config run live on the demo account (`--mode live`) or as a signal run that places nothing on MT5 (`--mode signal`), started and stopped from `bt live`.
- 2.2 Live mode never starts on a non-demo account and never sends an order once the account stops being demo.
- 2.3 Any number of runs at once; each acts only on its own MT5 orders and positions, which carry its ID.
- 2.4 Runs survive restarts of the `live` service, deploys and reboots, catching up on missed bars without acting on them.
- 2.5 Live and signal runs are runs of `/api/v1/runs` with `mode` and `status` (`B4-api` D-3), open from their link and show their bars, orders and trades as of the request.

## 3. Non-goals

- 3.1 `B3.4`, `BTS-1.12`, `ARCH-5.2` — starting and stopping from the UI and the API, and the Stop dialog with its close choice, belong to `B3-live-view` (with `B3.9`, `B3.11`, `BTS-1.37`, `BTS-1.39`). This spec adds only the CLI half of B3.4, so a run can be started on the server before the UI exists. Whether `PUBLIC_ACCESS=open` exposes live controls is also `B3-live-view`'s (`B6-open-access` 3.2). *Changed after this spec was done, by B3-live-view 1.4, 2026-12-14: row 31 of `backtester/main-spec` was split (founder); starting and stopping from the UI and the API, the Stop dialog and live controls under `PUBLIC_ACCESS=open` belong to `B3-live-launcher`.*
- 3.2 `B3.6`, `B3.7` — retries and handling of requotes, reconnect handling and logging, and the live run log belong to `B3-live-events`. Here an order MT5 refuses is recorded as refused and the run goes on (AC-21).
- 3.3 `B3.8`, `BTS-1.5` — trade signals (their record, storage in the database and push through the webhook) and `live_run.problem` events belong to `B3-live-events`; they are built from the entry orders a signal run records here (D-4).
- 3.4 `B3.10` — the drift check belongs to `B3-drift-check`.
- 3.5 Demo account expiry and terminal health alerts — `B5.4`.
- 3.6 MCP tools for live runs — read tools come with `B3-live-view` (`B4-mcp` 3.2); starting and stopping is never an MCP tool (ARCH-5.2). *Changed after this spec was done, by B3-live-view 1.4, 2026-12-14: row 31 of `backtester/main-spec` was split (founder); MCP read tools for live runs belong to `B3-live-launcher`.*
- 3.7 Decisions inside a bar on ticks — strategies decide on closed bars in every mode (`B1-strategy-sdk` D-3); only MT5 acts on ticks, for pending orders, stops and targets (D-3).
- 3.8 Bars and chart elements before a run's start — the warm-up feeds the strategy but is not stored with the run (D-5).

## 4. User stories

- 4.1 As the admin, I start `sample_ma_cross/eurusd_m1` live on the server with `bt live start`, open its link and see its orders on the demo account, each with the run ID in its MT5 comment.
- 4.2 As the admin, I deploy while two runs trade; after the deploy both are running again, and neither sent an order for a bar that closed while it was down.
- 4.3 As the admin, I stop a run with `bt live stop --keep-positions`, so its open position runs to its stop or target on MT5.

## 5. Acceptance criteria

### Starting (B3.1, B3.2)

- **AC-1** WHEN `bt live start <config> --mode live|signal [--from YYYY-MM-DD]` names a valid strategy config and every check of AC-3–AC-6 passes, `bt` shall create a run with `mode` `live` or `signal`, `status` `running` and `requester` `admin`, print its run ID and link, and exit 0. (covers `B3.1`, `B3.4`, `B3.5`) *Changed after this spec was done, by live-start-2026-12-15 AC-5, AC-7 (D-1), 2026-12-15: `bt live start` prints the link once the run's folder exists, waiting up to 60 s; a run still starting prints its run ID and a still-starting note and exits 0, and a run that failed to start prints its error and exits 1.*
- **AC-2** IF the config is missing, not readable JSON or fails its type's schema or a range, THEN `bt live start` shall exit 1 with a message that names the config path and what is wrong, and create no run, as `bt run` refuses it. (covers `B3.1`) *Changed after this spec was done, by B3-live-launcher AC-48, AC-49 (D-8), 2026-12-15: in `--mode live` the config's Costs are neither checked nor stored; a missing or invalid `costs` does not refuse the start.*
- **AC-3** IF `--mode live` is given and the account's trade mode is not demo, THEN `bt live start` shall exit 1 with a message saying the account is not a demo account, create no run and send no order. (covers `B3.2`, `BTS-1.26`, `ARCH-7.2`)
- **AC-4** IF the terminal is logged in to another account than the target's `MT5_LOGIN` and `MT5_SERVER`, THEN `bt live start` shall exit 1 with a message that names both accounts, and create no run. (covers `B3.2`, `BTS-1.26`)
- **AC-5** IF `--mode live` is given and the account's margin mode is netting, THEN `bt live start` shall exit 1 with a message saying runs need a hedging account, and create no run (D-8). (covers `B3.3`)
- **AC-6** IF an instrument of the config has no broker name in the account's broker profile, THEN `bt live start` shall exit 1 with a message that names the instrument and the profile, and create no run. (covers `B3.1`)
- **AC-7** WHERE `--mode signal` is given, `bt live start` shall start the run whatever the account's trade mode and margin mode (D-4). (covers `B3.1`)
- **AC-8** IF the `live` service has not taken the run within 30 s **[P]**, THEN `bt live start` shall exit 1 with a message saying the `live` service is not running, and the run shall never start. (covers `B3.1`)
- **AC-9** The `--from` date shall default to 90 days **[P]** before the start; IF it is not a date before the start, THEN `bt live start` shall exit 1 naming `--from` and create no run. (covers `B3.1`)

### Warm-up and steps (B3.1)

- **AC-10** WHEN a run starts, the strategy shall get the steps from `--from` up to the start before any step after it, and the run shall record no order, fill or trade for those steps and send nothing to MT5 for them (D-5). (covers `B3.1`)
- **AC-11** The strategy shall get, at each step of a live or signal run, the same closed bars, timeframes and step times that the engine gives it when it runs the same config over the same M1 bars from the run's warm-up start (D-5). (covers `B3.1`, `ARCH-4.4`)
- **AC-12** WHEN MT5 shows the first M1 bar after a step, a live run shall send to MT5 the orders the strategy placed at that step within 10 s **[P]**. (covers `B3.1`, `BTS-1.3`)
- **AC-13** WHILE a run waits for bars because the market is closed, it shall stay `running` and record no error. (covers `B3.1`)

### Live mode on MT5 (B3.1, D-3)

- **AC-14** WHEN a live run's strategy places a market order, the run shall open an MT5 position of its side and volume with the order's stop loss and take profit. (covers `B3.1`, `BTS-1.3`)
- **AC-15** WHEN a live run's strategy places a limit or stop order, the run shall place an MT5 pending order of that type, side, price, volume, expiry, stop loss and take profit. (covers `B3.1`)
- **AC-16** WHEN a live run's strategy changes or cancels a pending order, or changes the position's stop loss or take profit, the run shall change or cancel the MT5 order, or set the new levels on every MT5 position of the run. (covers `B3.1`) *Changed after this spec was done, by B1-independent-positions AC-39 (D-8), 2026-12-17: in `hedging` mode a stop change sets the levels on that position's MT5 position only.*
- **AC-17** WHEN a live run adds to its position in the same direction, the run shall open another MT5 position with the run's current stop loss and take profit, and the strategy shall see one position with the summed volume at the volume-weighted average price. (covers `B3.1`) *Changed after this spec was done, by B1-independent-positions AC-37 (D-8), 2026-12-17: in `hedging` mode each fill is its own position backed by one MT5 position.*
- **AC-18** WHEN a live run's strategy closes part of its position, the run shall close that volume from its oldest MT5 positions first. (covers `B3.1`) *Changed after this spec was done, by B1-independent-positions AC-38 (D-8), 2026-12-17: in `hedging` mode a close takes volume from the named position's MT5 position only.*
- **AC-19** WHEN an order of a one-cancels-other group fills on MT5, or another order rule MT5 has no equivalent for is met (such as a cancel on touch), the run shall cancel or change the orders it affects within 10 s **[P]** after it sees the fill or the M1 bar. (covers `B3.1`)
- **AC-20** WHEN a live run's position becomes flat, the run shall record one trade whose entry and exit prices, volume, commission, swap and profit are those MT5 reports for the run's deals. (covers `B3.1`, `BTS-1.3`)
- **AC-21** IF MT5 refuses an order of a live run, THEN the run shall record it as a refused order with MT5's return code and comment as its reason, and go on to the next step. (covers `B3.1`) *Changed after this spec was done, by B3-live-events AC-1, AC-3 (D-4), 2026-12-14: a market order or close MT5 requotes (10004, 10020, 10021) is sent again up to 3 times within 10 s before it is recorded as refused.*
- **AC-22** The account a live run's strategy reads (balance, equity, margin for sizing) shall be the config's balance and leverage plus the run's own closed and floating P&L, not the demo account's (D-6). (covers `B3.1`, `B3.3`)

### Signal mode (B3.1, D-4)

- **AC-23** WHILE a signal run runs, it shall send no operation to MT5 that places, changes, cancels or closes an order or position. (covers `B3.1`)
- **AC-24** WHEN a signal run and the engine run the same config over the same M1 bars from the run's warm-up start, the engine trading only from the run's start with the warm-up's orders dropped (D-5), they shall record the same orders, fills and trades. (covers `B3.1`, `BTS-1.3`)

### Several runs (B3.3)

- **AC-25** The live runner shall give every MT5 order and position a live run opens a magic number that no other run has and a comment that holds the run ID. (covers `B3.3`, `ARCH-3.8`)
- **AC-26** The live runner shall place, change, cancel and close for each run only the MT5 orders and positions with that run's magic number, and leave every other order and position, including those opened by hand, unchanged. (covers `B3.3`, `ARCH-3.8`)
- **AC-27** WHEN two live runs trade the same symbol at once, each run's position, orders and trades shall hold only its own MT5 orders, positions and deals. (covers `B3.3`)

### Stopping

- **AC-28** WHEN `bt live stop <run_id>` names a running live run, the run shall cancel its pending orders, close its positions at market, record those closes, end `stopped`, and `bt` shall exit 0 (D-7). (covers `B3.1`, `B3.4`)
- **AC-29** WHERE `bt live stop` gets `--keep-positions`, the run shall cancel its pending orders, leave its positions open on MT5 with their stop loss and take profit, record each position it left (ticket, side, volume, open price), and end `stopped` (D-7). (covers `B3.1`, `B3.4`)
- **AC-30** WHEN `bt live stop <run_id>` names a running signal run, the run shall end `stopped` and `bt` shall exit 0. (covers `B3.1`, `B3.4`)
- **AC-31** IF `bt live stop` names an ID that is no run, or a run that is not `running`, THEN it shall exit 1 with a message that names the ID and, for a run, its status. (covers `B3.4`)
- **AC-32** IF a run cannot cancel or close all its MT5 orders and positions within 60 s **[P]** of a stop, THEN it shall end `stopped`, record each one it left, and `bt live stop` shall exit 1 naming them. (covers `B3.1`)
- **AC-33** WHEN a run has ended `stopped` or `failed`, it shall send nothing more to MT5, and its run folder shall never change again (D-1). (covers `B3.1`, `B3.3`)
- **AC-34** WHEN `bt live list` runs, it shall print one line per `running` live or signal run with its run ID, strategy, mode, requester, start time and link, or a line saying there are none, and exit 0. (covers `B3.4`, `B3.5`)

### Restarts and failures (B3.5)

- **AC-35** WHEN the `live` service starts, after its own restart, a deploy or a host reboot, every run that was `running` shall be running again, with the strategy, mode, requester, start time and warm-up start it had. (covers `B3.5`)
- **AC-36** WHEN a run resumes, the strategy shall get every step from the warm-up start up to the resume, and the run shall send no order and record no order for the steps that closed after it stopped and before it resumed; it shall trade from the first step after the resume (D-5). (covers `B3.5`)
- **AC-37** WHEN a live run resumes, it shall keep its MT5 positions and pending orders as they are, and record each fill and close MT5 made for it while it was down, with MT5's price and time. (covers `B3.5`, `B3.3`)
- **AC-38** WHILE the bridge or the terminal is unavailable, a run shall stay `running`, send nothing, and resume as AC-36 and AC-37 say once they answer again. (covers `B3.5`)
- **AC-39** IF a run resumes and its strategy type's version differs from the one it started with, THEN it shall end `failed` with an error naming both versions, after closing out as AC-28 says (D-9). (covers `B3.5`)
- **AC-40** IF the strategy raises at a step of a run, THEN the run shall end `failed` with an error naming the strategy type, the step time and the exception, after closing out as AC-28 says. (covers `B3.1`)
- **AC-41** IF the account's trade mode is not demo while a live run runs, THEN the run shall send no further order and end `failed` with an error saying the account is not a demo account. (covers `B3.2`, `ARCH-7.2`)
- **AC-42** IF the account is not demo, THEN the bridge shall refuse every operation that places, changes, cancels or closes an order or position with `not a demo account, no order placed`, and send nothing to the terminal (D-3). (covers `B3.2`, `BTS-1.26`)

### Runs in the API and viewer (`B4-api` D-3)

- **AC-43** WHILE a run is `running`, `GET /api/v1/runs` shall list it with its `mode`, `status` `running` and `link`, and its summary, trades and run viewer shall show its bars, orders and trades from its start up to the last closed M1 bar it recorded. (covers `B3.1`, `B3.5`)
- **AC-44** WHEN a run ends, the API shall show it with `status` `stopped` or `failed` and, for `failed`, the error. (covers `B3.1`, `B3.5`)
- **AC-45** The tier counts of `GET /api/v1/strategies` shall not count live or signal runs, and no job shall reuse one (B4.8). (covers `B3.1`)
- **AC-46** The record of a live or signal run shall hold its mode, account login and server, broker profile, strategy type and version, config, warm-up start and start time, and, once it ends, its end time and how it ended. (covers `B3.1`, `B3.5`)
- **AC-47** IF `DELETE /api/v1/runs/{run_id}` or `DELETE /api/v1/strategies/{type}/{name}` would delete a `running` run, THEN the API shall answer 409 with a `detail` that names the running run IDs, and delete nothing. (covers `B3.5`)

### Events and service

- **AC-48** WHEN a run starts, resumes after a restart, ends `stopped` or ends `failed`, `backtester` shall store an event of type `live_run.status` in the envelope of `B4-api` AC-24, with `job_id` null and `data` holding `status` (`started`, `restarted`, `stopped` or `failed`), `mode`, `strategy`, `link` and `error`. (covers `B3.5`)
- **AC-49** WHERE `RUN_MEMORY_MIB` is set, a job's or `bt run`'s memory wait (`B4-jobs` AC-17) shall not count live or signal runs (D-10). (covers `B3.3`)
- **AC-50** WHEN `./deploy.sh <target>` exits 0, the `live` service shall be running, and `./status.sh <target>` shall show it with the number of running runs. (covers `B3.5`)
- **AC-51** WHEN `./deploy.sh server` has exited 0 and the EURUSD market is open, `bt live start strategies/sample_ma_cross/eurusd_m1.json --mode live` shall place at least one MT5 order within 1 h whose comment holds the run ID; after a second `./deploy.sh server` the run shall be `running` with no order for a step that closed while it was down; and after `bt live stop` it shall hold no MT5 order or position. (covers `B3.1`, `B3.3`, `B3.5`, `ARCH-2.5`)
- **AC-52** WHEN a signal run resumes, it shall hold the simulated position and pending orders it had when it stopped, and record each fill, stop loss and take profit its simulated broker gives them on the M1 bars it missed, with the prices a backtest would fill them at (D-11). (covers `B3.5`)
- **AC-53** IF the `live` service has not taken a stop request within 30 s **[P]**, THEN `bt live stop` shall exit 1 with a message saying the `live` service is not running, and keep the stop request. (covers `B3.4`, `B3.5`)
- **AC-54** WHEN the `live` service starts and a run has a stop request it has not carried out, the run shall stop as AC-28–AC-30 say before it acts on any step. (covers `B3.5`)

## 6. Edge cases

- 6.1 Start on a weekend → the run starts, warms up and waits for bars (AC-13).
- 6.2 `--from` before the cached history → the run reads what the cache and MT5 have, as `bt run` does (`B1-market-data`); bars MT5 no longer serves are missing from the warm-up.
- 6.3 Downtime of days → the catch-up replays every missed step with no orders (AC-36); a pending order may have filled and a stop hit meanwhile on MT5, and the run records both (AC-37).
- 6.4 A position closed or an order cancelled by hand in the terminal → the run sees it gone at its next read and records the close with MT5's price (AC-20, AC-37); it never reopens it.
- 6.5 The strategy enters against its open position → refused before MT5, as a backtest refuses it (`B1-execution` D-3).
- 6.6 Two runs of the same config at once → allowed; each has its own ID and positions (AC-25, AC-27).
- 6.7 `bt live stop` while the market is closed → closes fail; AC-32 applies and the positions keep their stops on MT5.
- 6.8 Stop requested during the catch-up → the run stops at once, with no orders for the catch-up steps (AC-36).
- 6.9 A deploy that changes only engine code → the run resumes on it (AC-39 checks only the strategy type's version).
- 6.10 An MT5 order of the run with no matching record after a crash (sent, answer lost) → found by its magic number at resume and adopted (AC-37).
- 6.11 `bt runs reindex` while runs are running → they stay listed with their status (D-1).
- 6.12 `bt live stop` while the `live` service is down → `bt` exits 1 after 30 s (AC-53); the run stops when the service is back, before it trades again (AC-54).
- 6.13 A signal run's stop loss reached while the `live` service is down → recorded at the price a backtest gives on the missed M1 bars (AC-52).

## 7. Non-functional requirements

- 7.1 Safety: orders reach MT5 only on the demo account, checked at start (AC-3), while running (AC-41) and by the bridge on every order operation (AC-42; ARCH-7.2, ARCH-3.11). No run touches an order it did not open (AC-26).
- 7.2 Load on the terminal: a run reads only the bars the cache lacks, then the newest M1 bars per instrument, and its own orders, positions and deals (ARCH-3.6); runs of the same instrument may share reads.
- 7.3 Reliability: the `live` service restarts on its own after a crash, and runs resume (AC-35). Positions keep their stop loss and take profit on MT5 while it is down (D-3).
- 7.4 Observability: each run start, resume, order sent, MT5 answer and end logs one JSON line with the run ID to the `live` service log; `./logs.sh <target>` shows it.

## 8. Inputs (provenance)

- 8.1 Strategy configs, repo and saved — [reused: `B1-strategy-sdk`, `B4-launcher` D-1]
- 8.2 Strategy types and the engine's step model — [reused: `B1-strategy-sdk` D-2, D-3, `B1-execution`]
- 8.3 Simulated broker and costs, for signal runs — [reused: `B1-execution`, `B1-costs-margin`]
- 8.4 Warm-up bars of ended months — [deterministic: Parquet price cache]
- 8.5 Bars of the current month and new M1 bars — [external: MT5 via the bridge, bars the cache lacks once, then the newest M1 bars per instrument every few seconds per running run]
- 8.6 Orders, positions and deals of the run — [external: MT5 via the bridge, one request per order action plus a read of the run's orders, positions and deals per step]
- 8.7 Account trade mode, margin mode and login — [external: MT5 via the bridge, at start and before every order (bridge check)]
- 8.8 Broker profile and account mapping — [reused: `B0-mt5-bridge` D-3, `B1-walking-skeleton` D-3]
- 8.9 Run folders, run index, event feed and webhook — [reused: `B1-run-store`, `B4-api` D-2, D-3, `B4-jobs`]
- 8.10 Live run state (strategy, mode, status, requester, start, warm-up start) — [deterministic: SQLite]

## 9. Untrusted inputs

- 9.1 MT5 texts: order and deal comments, return-code comments, symbol names — stored and shown as data, escaped in CLI output and API answers; never run or followed. An order whose magic number is not the run's is never acted on (AC-26).
- 9.2 `bt live` arguments (config path, run ID, `--from`) — the config validated as `bt run` validates it, the run ID checked against the run ID format before any path is built, `--from` parsed as a date.

## 10. Decisions

- **D-1** A live or signal run is stored in `runs/<run_id>/` from its start: its folder grows while it runs, and nothing in it changes after it ends. The run index lists it from its start with `mode` and `status`, and `bt runs reindex` rebuilds those from the folder. `implement` changes ARCH-2.6 ("written once") to say so (`backtester/main-spec` 4.3.3). Why: `B4-api` D-3 lists live runs with the same run ID, link, summary and trades as backtests, and the folder stays the source of truth a backup restores. Rejected: live data only in SQLite until the run ends — a second reader for every run endpoint, and a running run would be missing from backups' folders.
- **D-2** One long-running `live` compose service on the `backtester-app` image runs every live and signal run. The run state B3.5 names (strategy, mode, status, requester, start time, warm-up start) lives in SQLite, and the service resumes from it; `bt live` and later the API act on runs through that state. `implement` adds the `live` service to ARCH-6.9 (`backtester/main-spec` 4.2.1, D-7). Why: a run must outlive the command that started it and a deploy, and must not share a process with backtests. Rejected: a `worker` job — jobs have a timeout and a memory hold, and a live run never ends on its own; a process per run started by `bt` — it dies with the `--rm` container.
- **D-3** Live mode keeps a run's pending orders, stop losses and take profits on MT5 as real orders. A scale-in opens another MT5 position with the run's stops, a partial close takes the oldest positions first, and order rules MT5 has none for (groups, cancel on touch) are applied by the run when it sees the fill or bar. The bridge gains the operations this needs (pending orders, their change and cancel, stop changes, partial close, the run's orders and deals), each refused on a non-demo account (AC-42). This settles `B1-execution` 3.6 and `B0-mt5-bridge` 3.8, extends ARCH-3.11 (`implement` updates it), and changes `B0-mt5-bridge` AC-1 and AC-5. Why: stops then act on ticks and protect a position while the runner is down, and the drift check (B3.10) measures what real execution costs against the backtest. Rejected: the runner holding pending orders and stops and sending market orders when an M1 bar reaches them — closer to the backtest, but nothing protects a position during an outage, and fills come up to a minute late.
- **D-4** A signal run fills its orders on the simulated broker over live bars, with its config's costs, so it has orders, a position, trades and stats as a backtest has; it sends nothing that places, changes or closes anything on MT5, and may start on any account. `B3-live-events` builds trade signals from its entry orders (`backtester/main-spec` D-5). Why: the stage's "Done when" compares a signal run with a backtest over the same week, and the strategy needs its position to decide as it would in a backtest. Rejected: a broker that only records orders and never fills them — the strategy never sees a position and keeps entering. *Replaced by B3-live-events D-1, 2026-12-14, for what trade signals are built from: every order event, and the strategy's signals too.*
- **D-5** A run warms up by passing the strategy every step from its warm-up start (`--from`) up to its start with no order sent or recorded; it resumes by doing the same from the warm-up start up to the resume, then adopts its MT5 orders and positions as they are. The run's stored period, bars and elements begin at its start. Why: strategy types declare no warm-up length, and a full replay rebuilds the same strategy state the run had (ARCH-7.4), so a resume acts as if the run had not stopped, without acting on past bars (B3.5). Rejected: saving the strategy's state and loading it at resume — every strategy type would need to serialise its state; replaying only the missed bars — the strategy's in-memory state is lost with the process.
- **D-6** **[P]** A live run's strategy reads its own run account: the config's balance and leverage plus the run's own P&L, as in a backtest; MT5's own margin checks still refuse what the demo account cannot carry (AC-21). Why: runs share the demo account (ARCH-3.8), so sizing from its equity would let one run's losses shrink another's positions and break the comparison with backtests. Rejected: the demo account's balance and equity — couples runs to each other.
- **D-7** Stopping a run always cancels its pending orders; its positions are closed at market by default or, on request, left open with their stops and recorded as left (founder, 2026-12-14). A run that ends on its own (strategy error, version change) closes them, since nobody is asked. Why: a pending order left behind would open a position nobody manages, while a position left with its stop is a choice the admin may want. Rejected: always closing — the admin loses a trade that may still reach its target; always leaving — unmanaged positions after every stop.
- **D-8** Live mode refuses a netting account (founder, 2026-12-14). Why: on a netting account two runs on one symbol share one position, so one run's close or stop changes the other's volume, which breaks B3.3. Rejected: one run per symbol on a netting account — a limit no current need justifies; the MetaQuotes demo account is hedging.
- **D-9** **[P]** A run resumes on new code when its strategy type's version is unchanged, and ends `failed` when it changed. Why: a type's version marks a change in its results (`B1-strategy-sdk` D-8), so a run would mix two strategies; engine changes do not change a type's decisions. Rejected: resuming on any code — the run's record would name a version it no longer runs; failing on any deploy — every deploy would end every run.
- **D-10** **[P]** Live and signal runs are outside the `RUN_MEMORY_MIB` budget of `B4-jobs` D-3 (settles `B4-jobs` 3.7). Why: a run holds its warm-up and live bars only, a few MiB, and a live run cannot wait for memory as a job does. Rejected: holding an estimate — a long run would block backtests for days for memory it does not use.
- **D-11** A signal run resumes with the simulated position and pending orders it had when it stopped, and its simulated broker fills them on the M1 bars it missed, as a live run records what MT5 did while it was down (AC-37); the strategy's orders for the missed steps are dropped (AC-36) (founder, 2026-12-14). Why: the stage's "Done when" compares a signal run with the engine over the same week, and a deploy in that week must not break the comparison. Rejected: resuming flat — every restart would lose the run's open position and its trade.

## 11. Open questions

_None._
