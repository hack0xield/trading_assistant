# B3: Live events: requotes and outages handled, the live run log, trade signals and strategy signals sent to `agents`

- Status: done
- Stage: `B3.6`, `B3.7`, `B3.8` — Done when: "a strategy started from the UI trades on demo for a week unattended and its live view matches its log; a signal run's signals for that week match a backtest over the same week."
- Supersedes: `B4-api` D-2, in part (D-3); `B3-live-runner` D-4, in part (D-1)
- Changed later: B3-live-view (2026-12-14, after this spec was done): 3.1, 3.2
- Changed later: B3-drift-check (2026-12-15, after this spec was done): AC-19
- Changed later: B1-independent-positions (2026-12-17, after this spec was done): AC-17

## 1. Problem and motivation

- 1.1 A live run already records an order MT5 refuses and goes on, and waits out a terminal outage (`B3-live-runner` AC-21, AC-38). But a requote refuses a market order that one more try would fill, and outages, refusals, starts and restarts reach only the `live` service's JSON log. The admin cannot see them in the run, and nothing tells `agents` (B3.6, BTS-1.46).
- 1.2 The stage's "Done when" checks a week of unattended live trading against the run's log. A run's Log tab holds only backtest-style warnings, so there is no log of what the run did (B3.7).
- 1.3 Pattern alerts need validated strategies watching live prices to report what they see (BTS-1.5, BIZ §3). A signal run fills orders on the simulated broker, but nothing leaves `backtester`: the event types `trade_signal` and `live_run.problem` are reserved, not built (`B4-api` D-2).

## 2. Goals

- 2.1 A market order that MT5 requotes is tried again. Refusals, requotes and terminal outages of 60 s or more are logged in the run and sent to `agents`.
- 2.2 A live or signal run's Log tab holds what it did: every order event, each closed trade with its P&L, starts, resumes, stops and failures.
- 2.3 A signal run, and a live run started with signals on, sends every order event as a `trade_signal` event and every strategy signal as a `strategy_signal` event, to the event feed and the `agents` webhook; `agents` filters what it needs (D-1).
- 2.4 Signal events live in the feed for 24 h; the run folder keeps them for good (D-3).

## 3. Non-goals

- 3.1 `B3.9`, `BTS-1.37` — the Log tab and tables updating on their own while the run runs, and the summary's `since` with trade signals and problems (`B4-api` D-3): `B3-live-view`. *Changed after this spec was done, by B3-live-view 1.4, 2026-12-14: row 31 of `backtester/main-spec` was split (founder); the summary's `since` belongs to `B3-live-launcher`; the Log tab and tables updating on their own stay with `B3-live-view`.*
- 3.2 `B3.11` — a "send signals" choice in the live launcher: `B3-live-view`; here it is a `bt live start` option. *Changed after this spec was done, by B3-live-view 1.4, 2026-12-14: row 31 of `backtester/main-spec` was split (founder); the "send signals" choice in the live launcher belongs to `B3-live-launcher`.*
- 3.3 `BTS-1.18`, `BIZ-3.6` — choosing which signals reach which trader (validated strategies only, filters by instrument, pattern and session): `agents`. `backtester` sends every signal with its strategy's tier and latest backtest (D-6).
- 3.4 A separate trade signals table or endpoint — the run's orders, signals and log tables are the lasting record (D-3).
- 3.5 Retrying pending orders, order changes and cancels on a requote — the next step or sync repeats them (D-4).
- 3.6 Demo account expiry and terminal health alerts for the whole service — `B5.4`.
- 3.7 Signed webhooks, per-subscriber URLs or filters on the `backtester` side — one URL, as `B4-jobs` D-6 and `B4-api` D-2 keep it.
- 3.8 Log rows for strategy signals — they have their own Signals tab (`B2-run-panels`).
- 3.9 Later: one signal event per decision that groups its order events; a cap on events per run per day.

## 4. User stories

- 4.1 As the admin, I start `margin_zone_e50/eurusd_c` as a signal run; when it enters a zone and places a limit order, `agents` gets a `strategy_signal` for the zone and a `trade_signal` for the order, each with the strategy's tier and its latest backtest's link.
- 4.2 As the admin, after a week of live trading, I filter the run's Log tab to Warning and see every requote, refusal and outage, with the time each happened.
- 4.3 As the assistant, I read `GET /api/v1/events?type=trade_signal&after=<last>` after a restart and get the signals I missed in the last 24 h.

## 5. Acceptance criteria

### Requotes and refusals (B3.6)

- **AC-1** IF MT5 answers a live run's market order or market close with return code 10004 (requote), 10020 (prices changed) or 10021 (off quotes), THEN the run shall send it again at the current price, up to 3 more times within 10 s **[P]** of the first try (D-4). (covers `B3.6`)
- **AC-2** WHEN a retried order is done by MT5, the run shall record it filled once, with no `rejected` row for the tries before. (covers `B3.6`)
- **AC-3** IF the last try of AC-1 is refused too, or MT5 refuses an order with any other return code, THEN the run shall record the order as rejected as `B3-live-runner` AC-21 says. (covers `B3.6`)
- **AC-4** IF MT5's answer to an order is lost (the call fails with no answer), THEN the run shall not send that order again. (covers `B3.6`, `B3.3`)

### The live run log (B3.6, B3.7)

- **AC-5** WHEN a live or signal run records an order event (placed, changed, filled, cancelled, expired or rejected), its log shall get one row at the event's time, from `execution`, with `order_id` set to the event's order ID (null for an event of type `position`), whose message names the event, order type, side, volume and price (the fill price for `filled`), and the reason when there is one; the row's level shall be `warning` for `rejected` and `info` otherwise. (covers `B3.7`, `B3.6`, `BTS-1.46`)
- **AC-6** WHEN a live or signal run records a trade, its log shall get one `info` row from `execution` at the trade's exit time, with `trade` set to its number, whose message names the exit reason and the trade's net P&L in USD (profit plus commission and swap). (covers `B3.7`)
- **AC-7** WHEN MT5 answers an order with a return code of AC-1, the run's log shall get one `warning` row from `execution` with `order_id` set, whose message names the return code, MT5's comment and which try it was. (covers `B3.6`, `BTS-1.46`)
- **AC-8** WHEN a run starts, resumes after a restart of the `live` service, or ends `stopped`, its log shall get one `info` row from `run` at that time that says which; a resume's row shall name the first and last step that got no order, or say none did. (covers `B3.7`, `BTS-1.46`)
- **AC-9** WHEN a run ends `failed`, its log shall get one `error` row from `run` with the run's error. (covers `B3.7`)
- **AC-10** WHEN the terminal or the bridge has not answered a run for 60 s **[P]**, the run's log shall get one `warning` row from `run`, at the time it first did not answer, naming the error (D-5). (covers `B3.6`, `BTS-1.46`)
- **AC-11** WHEN the terminal answers again after an outage that got the row of AC-10, the run's log shall get one `info` row from `run`, at that time, naming the outage's length as `B2-run-panels` AC-10 writes lengths. (covers `B3.6`, `BTS-1.46`)
- **AC-12** IF the terminal or the bridge does not answer a run for less than 60 s, THEN the run's log shall get no row for it. (covers `B3.6`)
- **AC-13** The log rows of AC-5–AC-11 shall be stored in the run folder's log as every other row is (`B2-run-panels` AC-9), served by `GET /api/v1/runs/{run_id}/log` and counted in the Log tab and the warning strip. (covers `B3.7`, `BTS-1.46`)

### Which runs send signals (B3.8, D-2)

- **AC-14** WHEN `bt live start` gets `--signals` with `--mode live`, the run shall send signal events as AC-16–AC-20 say; without it, a live run shall send none. (covers `B3.8`)
- **AC-15** WHERE `--mode signal` is given, the run shall send signal events whether `--signals` is given or not. (covers `B3.8`, `BTS-1.5`)
- **AC-16** The record of a live or signal run shall hold whether it sends signals, and a resumed run shall keep that. (covers `B3.8`, `B3.5`)

### Signal events (B3.8, D-1)

- **AC-17** WHEN a run that sends signals records an order event, `backtester` shall store an event of type `trade_signal` in the envelope of `B4-api` AC-24, with `job_id` null, the run's ID and requester, and `data` holding the common fields of AC-19 and `order`: the event's `order_id`, `time`, `event`, `type`, `side`, `volume`, `price`, `sl`, `tp`, `expires`, `oco`, `fill_price` and `reason`, as the run's orders table holds them. (covers `B3.8`, `BTS-1.5`, `B4.12`) *Changed after this spec was done, by B1-independent-positions AC-36, 2026-12-17: `order` also holds `position_id` and `tag`.*
- **AC-18** WHEN a run that sends signals records a signal of its strategy, `backtester` shall store an event of type `strategy_signal` in the same envelope, with `data` holding the common fields of AC-19 and `signal`: its `number`, `time`, `name`, `price` and `text`, as `GET /api/v1/runs/{run_id}/signals` answers them. (covers `B3.8`, `BTS-1.5`)
- **AC-19** The `data` of every `trade_signal` and `strategy_signal` event shall hold `mode`, `strategy` (`type`, `name`, `version`), `instrument`, `timeframes` (in the config's order), `link` (the run's), `tier` (the strategy's current tier) and `backtest`: the `run_id` and `link` of the newest stored backtest under the run's strategy name, or null when there is none (D-6). (covers `B3.8`, `BTS-1.5`, `BTS-1.18`) *Changed after this spec was done, by B3-drift-check AC-20 (D-2), 2026-12-15: `backtest` is never a replay of a live or signal run.*
- **AC-20** WHEN MT5 shows the M1 bar that closes a step or reports the deal that fills an order, the `trade_signal` and `strategy_signal` events of what the run records for it shall be readable in `GET /api/v1/events` within 10 s **[P]**. (covers `B3.8`, `BTS-1.5`)
- **AC-21** IF a run records a signal at a warm-up step or at a catch-up step after a restart (`B3-live-runner` AC-10, AC-36), THEN it shall send no `strategy_signal` event for it. (covers `B3.8`, `B3.5`)
- **AC-22** WHEN a resumed run records the fills and closes made while it was down (`B3-live-runner` AC-37, AC-52), it shall send a `trade_signal` for each, with the time MT5 or the simulated broker gave it. (covers `B3.8`, `B3.5`)
- **AC-23** WHEN a stop closes out a run that sends signals, it shall send a `trade_signal` for each cancel and close it records. (covers `B3.8`)
- **AC-24** WHERE the target file sets `AGENTS_WEBHOOK_URL`, each `trade_signal`, `strategy_signal` and `live_run.problem` event shall be pushed as `B4-api` AC-28 says. (covers `B3.8`, `B4.12`)

### Problem events (B3.6)

- **AC-25** WHEN a live run records a `rejected` order event whose reason is MT5's refusal (its return code and comment, AC-3), `backtester` shall store a `live_run.problem` event with `job_id` null and `data` holding `problem` `order_rejected`, `mode`, `strategy` (`type`, `name`), `link`, `order_id` (null for an event of type `position`) and `message` naming MT5's return code and comment; a `rejected` event for an order not sent because the terminal did not answer (6.3), or refused by the run's own checks (6.11), shall get none. (covers `B3.6`)
- **AC-26** WHEN a run logs the outage row of AC-10, `backtester` shall store a `live_run.problem` event with `problem` `terminal_lost`, `order_id` null and `message` naming the error; WHEN it logs the row of AC-11, one with `problem` `terminal_back` and `message` naming the outage's length. (covers `B3.6`)

### Event retention (D-3)

- **AC-27** IF a `trade_signal` or `strategy_signal` event is older than 24 h **[P]**, THEN `backtester` shall delete it within 1 h **[P]**; every other event type shall be kept as `B4-api` AC-29 says. (covers `B3.8`)
- **AC-28** WHEN a run's signal events have been deleted from the feed, the run's orders, signals and log shall still hold every order event, signal and log row they came from. (covers `B3.8`, `B3.7`)

### Server (ARCH-2.5)

- **AC-29** WHEN `./deploy.sh server` has exited 0 and the EURUSD market is open, a `bt live start strategies/sample_ma_cross/eurusd_m1.json --mode signal` run shall give within 1 h at least one `trade_signal` and one `strategy_signal` in `GET /api/v1/events` with the run's ID, and its Log tab shall show an `info` row for its start and for each order event. (covers `B3.7`, `B3.8`, `ARCH-2.5`)

## 6. Edge cases

- 6.1 A requote on the last try at 10 s → the order is rejected (AC-3); the strategy sees it as refused, as in `B3-live-runner` AC-21.
- 6.2 MT5 answer lost (timeout) on a market order → not retried (AC-4); if MT5 opened it, the next read adopts it by its magic number (`B3-live-runner` 6.10).
- 6.3 Orders queued during an outage → rejected with the error, each with its `warning` row (AC-5) and a `trade_signal` with event `rejected`; no `live_run.problem` per order, the `terminal_lost` event covers them.
- 6.4 One outage with three runs running → three `terminal_lost` and three `terminal_back` events, one per run.
- 6.5 The terminal flaps every 30 s → no rows, no problem events (AC-12); the service's JSON log still shows each failed read.
- 6.6 A strategy that records a signal on every M1 step → one `strategy_signal` event per step (1440 a day); kept 24 h (AC-27).
- 6.7 A signal run whose strategy has no stored backtest → `backtest` null, `tier` as `GET /api/v1/strategies` gives it; `agents` decides (D-6).
- 6.8 A run's config saved under another name while it runs (`run-origin-2026-12-13` D-3) → the run keeps the new name in its record and index row, and events sent after that carry the new name and its latest backtest.
- 6.9 `agents` down for more than 24 h → signal events older than 24 h are gone from the feed; `live_run.*` and `job.finished` stay 30 days.
- 6.10 A pending order expires while the run is down → recorded at resume with its time (AC-22), so its `trade_signal` arrives late; the envelope's `time_utc` against `data.order.time` shows how late.
- 6.11 A refusal by the run's own checks before MT5 (`opposite_position`, `invalid_stops`) → a `rejected` order event with its row and `trade_signal`, but no `live_run.problem` (AC-25 covers MT5's refusals only).
- 6.12 A signal run hits a simulated stop loss → a `trade_signal` with event `filled`, type `position`, reason `stop_loss` and the exit's `fill_price`, as the orders table holds the exit; the closed trade gets its AC-6 row.
- 6.13 Runs stored before this spec → their logs keep the rows they had; nothing is backfilled.

## 7. Non-functional requirements

- 7.1 Load on the terminal: retries add at most 3 order requests per requoted market order; signal events add no MT5 request.
- 7.2 Load on `backtester`: one SQLite row and one webhook `POST` (up to 3 tries) per signal event; the feed deletes signal events after 24 h (AC-27).
- 7.3 Observability: every retry, outage start and end, and stored event logs one JSON line with the run ID to the `live` service log (`B3-live-runner` 7.4).

## 8. Inputs (provenance)

- 8.1 Order events, trades and strategy signals of the run — [reused: `B3-live-runner`, `B1-execution`]
- 8.2 MT5 return codes and comments of order answers — [external: MT5 via the bridge, the answers the run's order requests already get; at most 3 more requests per requoted market order]
- 8.3 Terminal and bridge availability — [reused: `B3-live-runner` AC-38, the reads a run already makes]
- 8.4 Strategy tier and the newest backtest under a strategy name — [deterministic: SQLite run index]
- 8.5 Event feed, its retention and the `agents` webhook — [reused: `B4-api` D-2, `B4-jobs` D-6]
- 8.6 Run log rows and the Log tab — [reused: `B2-run-panels` D-1]

## 9. Untrusted inputs

- 9.1 MT5 return-code comments and error texts — stored in log rows and events as data, escaped in API answers and the UI as every log message is; never run or followed.
- 9.2 Strategy signal names and texts — checked by the strategy SDK (`B1-execution` AC-36, AC-37: 1–40 and at most 200 characters, no control characters) before they are stored; sent as JSON strings, data for `agents`, never instructions.

## 10. Decisions

- **D-1** Every order event of the run goes out as a `trade_signal` and every signal its strategy records as a `strategy_signal`, both on the event feed and the webhook; `agents` filters what it needs, by type through `GET /api/v1/events?type=` or by fields (founder, 2026-12-14). The glossary's Signal and Trade signal say so. This replaces in part `B3-live-runner` D-4 ("builds trade signals from its entry orders"). Why: the consumer knows what a trader needs, and `backtester` then needs no rule for which events matter; two types let a reader take one kind without parsing the other. Rejected: one signal per entry order — fills, cancels and stops hit stay unknown to the trader; one `signal` type for both — confused with trade signals, which the roadmap also calls "signal".
- **D-2** Signal runs always send signal events; a live run sends them only when started with `--signals`, kept in its record through restarts (founder, 2026-12-14). Why: a live run's signals carry MT5's real fills, useful for alerts, but most live runs exist to test execution and their events would be noise. Rejected: live runs never — loses alerts from the account that trades; always — doubles events when a strategy runs both ways.
- **D-3** `trade_signal` and `strategy_signal` events are kept in the feed 24 h **[P]**; other types keep the 30 days of `B4-api` D-2. The lasting record of a signal is the run folder: its orders, signals and log tables. No separate signals table (founder, 2026-12-14). This replaces in part `B4-api` D-2 ("kept 30 days") and changes `B4-api` AC-29; `implement` updates ARCH-5.6 and `backtester/main-spec` 4.3.4 ("signals" in SQLite are the feed's events). Why: a signal is worth acting on only when it fires; the feed covers an `agents` restart, and the morning brief reads the run's summary `since` from the run folder (`B4-api` D-3). Rejected: 30 days — up to thousands of stale rows a day per run; a permanent signals table with an endpoint — a second copy of the run's orders with no reader.
- **D-4** **[P]** Only requotes, changed prices and off quotes (10004, 10020, 10021) are retried, and only for market orders and closes, at most 3 more times within 10 s; a lost answer is never retried. Why: these codes mean MT5 did not execute, so a retry cannot double a position; after a lost answer MT5 may have executed, and the next read adopts it (`B3-live-runner` 6.10). Rejected: retrying timeouts — can open two positions; retrying pending orders — the next step places them again if the strategy still wants them.
- **D-5** **[P]** An outage counts once the terminal or bridge has not answered a run for 60 s: one `warning` row and a `terminal_lost` event, then one `info` row and a `terminal_back` event when it answers. Why: the run polls every few seconds, so single failed reads are common and harmless (`B3-live-runner` AC-38); 60 s is a bar the strategy may miss. Rejected: a row per failed read — floods the log; one event for the service instead of per run — the run's log is where the admin reads it, and the per-run envelope needs no new shape.
- **D-6** Each signal event carries the strategy's tier and its newest stored backtest (run ID and link); `backtester` does not hold back signals of strategies that are not validated. Why: BIZ-3.3 needs the historical stats behind an alert, and BTS-1.18 is a rule on what feeds alerts, which `agents` applies (3.3); B3.8's "link to the strategy's latest run" is this backtest. Rejected: sending only validated strategies' signals — a signal run of a new strategy would show nothing in the feed to compare with a backtest.

## 11. Open questions

_None._
