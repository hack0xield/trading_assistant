# B3: Live launcher: start and stop live and signal runs from the UI, the `since` summary and MCP read tools

- Status: done
- Stage: `B3.4`, `B3.11` — Done when: "a strategy started from the UI trades on demo for a week unattended and its live view matches its log; a signal run's signals for that week match a backtest over the same week."
- Supersedes: — (settles `B6-open-access` 3.2 in D-6; fills the `since` summary `B4-api` D-3 reserved, in D-3)
- Changed later: live-start-2026-12-15 (2026-12-15, after this spec was done): AC-17, AC-24, AC-27
- Changed later: B1-independent-positions (2026-12-17, after this spec was done): AC-36, AC-39

## 1. Problem and motivation

- 1.1 Live and signal runs start and stop only through `bt live start|stop` on the server (`B3-live-runner` AC-1, AC-28). The web UI, the main interface (BTS-1.29), has no Live or Signal on Launch and no Stop… in the run viewer or on Live now, though the approved design has them (`backtester/web/DESIGN.md`: Launch, LaunchLiveDark, RunViewerLive, Runs artboards). The stage's "Done when" starts its strategy from the UI (BTS-1.39, BTS-1.12).
- 1.2 The morning brief asks each running run's summary what happened since the last brief (`B4-api` D-3), but the API checks `since` and ignores it: the answer is the whole run's summary (found 2026-12-14).
- 1.3 The assistant has no MCP tool shaped for live runs: `find_runs` lists them by `mode` and `status`, but the `running` filter of `B3-live-view` AC-29 is not one of its arguments (`B4-mcp` 5.1). Starting and stopping must never reach it (ARCH-5.2).
- 1.4 User: the admin (the founder), on desktop for Launch and on desktop or phone for Stop… (BTS-1.43); the assistant, reading for a trader.
- 1.5 Since D-8 a live run's record holds no Costs, so Save as config… in its viewer is refused with 422 naming `costs` (a saved config needs valid Costs), and Rerun, `bt rerun` and `rerun_of` need a spread the admin must enter or guess (found 2026-12-15, plan R3.2).

## 2. Goals

- 2.1 Pick a strategy on Launch, switch to Live or Signal, change parameters as for a backtest, confirm, and land on the new run's viewer, updating on its own (B3.11, BTS-1.39).
- 2.2 Stop a run from its viewer or from Live now, choosing for a live run whether its open positions stay on MT5 with their stops (B3.4, `B3-live-runner` D-7).
- 2.3 See before starting which demo account the run will trade on, whether live mode accepts it, and the account's balance and equity now.
- 2.4 The assistant lists running runs with their open position and link, and reads what a run did since a given time; it can never start or stop one (B3.11, ARCH-5.2).
- 2.5 Save a live run as a config, or rerun it as a backtest, with no extra input: its Costs become each M1 bar's real spread (D-9).

## 3. Non-goals

- 3.1 `B3.10` — the drift check: `B3-drift-check`.
- 3.2 The warm-up start (`bt live start --from`) in the form — Later; runs from the UI warm up from 90 days before the start, as the CLI's default (D-7).
- 3.3 Refreshing the Demo account now panel on its own, and an account equity history — Later; the panel reads the account once when Launch opens (D-2), and nothing stores the account's equity over time (`B3-live-view` D-3).
- 3.4 Launch, Rerun and the job page on phones — the control panel is desktop-first (BTS-1.43, `B4-launcher` 3.3); Stop… works on phones (AC-27).
- 3.5 Rerun of a live or signal run as a live run — Rerun stays as `B4-launcher` built it: it opens the Backtest form (6.9).
- 3.6 Starting or stopping through MCP or the v1 contract — never (ARCH-5.2, D-1).
- 3.7 A server-side guard against two identical starts — two runs of one config at once are allowed (`B3-live-runner` 6.6); the UI sends one request per confirmation (AC-16).
- 3.8 A message that a live start ignored the config's Costs — the AC-6 row says it in the form; the API and `bt live start` say nothing (D-8).

## 4. User stories

- 4.1 As the admin, I open Launch, pick `margin_zone_e50/eurusd_c`, press Live, see `✓ Demo account` and the account's equity, switch `take_profit` to `mz100`, press Start live run…, confirm, and land on the run's viewer showing `● Live`.
- 4.2 As the admin, on my phone, I open a live run and press Stop…, choose Stop to keep its position with its stop loss and take profit, and see `◌ Stopping…`, then `■ Stopped`.
- 4.3 As the assistant preparing the morning brief, I call `list_live_runs`, then `get_run_summary` with `since` at the last brief for each run, and report the trades, net P&L, open position and problems since then.

## 5. Acceptance criteria

### Launch: Live and Signal (B3.11, BTS-1.39, D-2)

- **AC-1** WHEN the admin opens Launch on a type's defaults or a config, the form header shall show a segmented control Backtest · Live · Signal with Backtest pressed, and a line under it saying what the pressed mode does; a rerun form shall show no segments. (covers `B3.11`, `BTS-1.39`)
- **AC-2** WHEN the admin presses Start live… on the Runs page, the UI shall open Launch with Live pressed, on the entry of the type and strategy the Runs page's path names, or the first type's defaults when it names none. (covers `B3.11`, `BTS-1.39`)
- **AC-3** WHEN the admin switches the segment, the form shall keep every field's value, its `edited` mark and its error, and the summary panel's edited count. (covers `B3.11`, `BTS-1.39`)
- **AC-4** WHILE Live or Signal is pressed, the form shall show in place of `period.from` and `period.to` one read-only row saying the run trades from the first bar that closes after Start and runs until it is stopped, and shall neither show nor check the period. (covers `B3.11`)
- **AC-5** WHILE Live or Signal is pressed, the Account group (balance, leverage) shall stay editable, its rows saying that the run sizes its orders from this balance and its own P&L, not from the demo account's (`B3-live-runner` D-6). (covers `B3.11`, `BTS-1.39`)
- **AC-6** WHILE Live is pressed, the form shall show in place of the Costs group one read-only row saying the run pays the broker's real spread and commission and the config's costs apply to backtests and signal runs; WHILE Signal is pressed, Costs shall stay editable as for a backtest (`B3-live-runner` D-4, D-8). (covers `B3.11`)
- **AC-7** WHILE Live or Signal is pressed, the form shall show a read-only Demo account group with the terminal's account (server and login) from the read of AC-12, and, for Live, an account check row that reads `✓ Demo account` for a demo hedging account, or else names why live mode refuses it (not a demo account, a netting account) as `B3-live-runner` AC-3 and AC-5 say. (covers `B3.11`, `BTS-1.26`, `B3.2`)
- **AC-8** IF Live is pressed and the account check of AC-7 names a refusal, THEN the summary panel shall show that reason and keep Start live run… disabled. (covers `B3.11`, `B3.2`, `BTS-1.26`)
- **AC-9** WHILE Live is pressed, the form shall show a Send trade signals to the assistant on/off control, Off when the form opens; WHILE Signal is pressed, it shall show it On and not editable (`B3-live-events` D-2). (covers `B3.11`)
- **AC-10** WHILE Live or Signal is pressed, the summary panel shall show the strategy type and version, the config name or "defaults", the instrument and timeframes, the account (server, login and whether it is demo) in place of the period, the risk, the edited fields as `B4-launcher` AC-11 shows them, and a primary button Start live run… or Start signal run…. (covers `B3.11`, `BTS-1.39`)
- **AC-11** WHILE Live or Signal is pressed, the Start button shall stay disabled while a field is wrong as `B4-launcher` AC-8 says, leaving out its period checks and, WHILE Live is pressed, its Costs checks (D-8). (covers `B3.11`)

### Demo account now (D-2)

- **AC-12** WHEN Launch opens with Live or Signal pressed, or the admin first presses one of them, the page shall show beside the summary a Demo account now panel with the terminal (connected, with the local time it was read, or not answering), the account (server and login), its balance and equity in USD as MT5 reports them at that read, the running live and signal runs (their number, and each run's strategy name and mode), a Live now › link to the Runs page, and a note that every live run shares this account and its equity is theirs together. (covers `B3.11`, `BTS-1.39`, `ARCH-3.8`)
- **AC-13** IF the bridge or the terminal does not answer the read of AC-12, THEN the panel shall say the terminal is not answering, show `—` for the account, balance and equity, and the account check of AC-7 shall say the account could not be checked. (covers `B3.11`)

### Starting (B3.4, B3.11, D-1)

- **AC-14** WHEN the admin presses Start live run… or Start signal run…, the UI shall open a confirmation dialog whose title asks to start a live run on the demo account or a signal run, whose text names the strategy and says that a live run places real orders on the demo account, sized as the form says, or that a signal run sends a trade signal at each entry and places no orders, with Cancel and a Start live run or Start signal run button. (covers `B3.11`, `BTS-1.39`)
- **AC-15** WHEN the admin confirms, the UI shall send one start request with the mode, the send-signals choice and the form's config as `B4-launcher` AC-12 and AC-13 send a job's: `strategy` with `overrides` holding exactly the fields that differ from the config file (a dropped key as `null`, `B4-launcher` D-6) for a form started from a config, or the whole `config` for a form started from a type's defaults; WHILE Live is pressed, neither `config` nor `overrides` shall hold a `costs` key (D-8). (covers `B3.11`, `B3.4`)
- **AC-16** WHILE a start request has no answer, the dialog's Start button shall be disabled, so one confirmation starts at most one run. (covers `B3.11`)
- **AC-17** WHEN the start endpoint gets a valid request and every check of `B3-live-runner` AC-3–AC-7 passes for its mode, the API shall create the run as `bt live start` creates it (`mode`, `status` `running`, warm-up start 90 days before the start, D-7), with the send-signals choice in its record (`B3-live-events` AC-16) and the requester of the `X-Requester` header or `admin`, and answer 201 with its `run_id` and `link` once the `live` service has taken it. (covers `B3.4`, `B3.11`) *Changed after this spec was done, by live-start-2026-12-15 AC-1, AC-3, AC-7 (D-1), 2026-12-15: the 201 comes once the run's folder exists, waiting up to 60 s after the take; a run still starting then answers 202 with no link and a `detail`, and a run that failed to start answers 422 with its run ID and error.*
- **AC-18** WHEN a run starts from `strategy` and `overrides`, its record shall hold the merged config and the config's name; WHEN it starts from a whole `config`, an empty strategy name (`B4-launcher` D-2); a live run's config holds no `costs` (AC-49). (covers `B3.11`)
- **AC-19** WHEN the API answers the start with 201, the UI shall close the dialog and open `/runs/<run_id>`, where the run updates on its own (`B3-live-view` AC-1). (covers `B3.11`, `BTS-1.39`, `BTS-1.37`)
- **AC-20** IF the config, `overrides` or `config` fail the type's schema or a range, Costs left out in live mode (AC-48), or the body holds none or both of `strategy` and `config`, THEN the API shall answer 422 with a `detail` naming the field, and create no run. (covers `B3.11`)
- **AC-21** IF a check of `B3-live-runner` AC-3–AC-6 refuses the start, THEN the API shall answer 422 with a `detail` that says what `bt live start` says for it, and create no run and send no order. (covers `B3.4`, `B3.2`, `BTS-1.26`)
- **AC-22** IF the bridge or the terminal does not answer the start's checks, THEN the API shall answer 503 with a `detail` naming MT5 as unavailable, and create no run. (covers `B3.4`)
- **AC-23** IF the `live` service has not taken the run within 30 s (`B3-live-runner` AC-8), THEN the API shall answer 503 with a `detail` saying the `live` service is not running, and the run shall never start. (covers `B3.4`)
- **AC-24** IF the API answers the start with an error, or gives no answer, THEN the dialog shall close, the summary panel shall show the `detail` or that the server did not answer, the form shall keep its values, and no page shall open. (covers `B3.11`) *Changed after this spec was done, by live-start-2026-12-15 AC-4 (D-1), 2026-12-15: a 202 "still starting" answer is handled the same way, its text with the run ID in the summary panel.*

### Stopping (B3.4, D-5)

- **AC-25** WHILE a live or signal run is `running`, has no stop request and writes are allowed (`GET /api/v1/access`), the run viewer's header shall show an outline Stop… button, on desktop and on phones. (covers `B3.4`, `BTS-1.12`)
- **AC-26** WHILE the Runs page shows Live now (`B3-live-view` AC-21), each row of a run with no stop request shall end with a Stop… button where writes are allowed. (covers `B3.4`, `BTS-1.12`)
- **AC-27** WHEN the admin presses Stop… on a live run, the UI shall open a dialog whose title asks to stop the live run and whose text names the strategy and says it places no new orders, with Cancel, Stop (its text saying open positions stay on the demo account with their stop loss and take profit) and Stop and close all; on a signal run, with Cancel and Stop only. (covers `B3.4`, `B3.11`) *Changed after this spec was done, by live-start-2026-12-15 AC-17, AC-18, 2026-12-15: Stop's note (and on a live run Stop and close all's) moved from the button into the dialog's body, and the buttons are one line of text each; a signal run's dialog shows Stop's note too (live-start 6.5).*
- **AC-28** WHEN the admin chooses Stop or Stop and close all, the UI shall send one stop request for the run, with keep positions true for Stop on a live run and false for Stop and close all. (covers `B3.4`)
- **AC-29** WHEN the stop endpoint names a `running` run with no stop request, the API shall store the stop request with its keep-positions choice as `bt live stop` stores it, and answer 202; the run shall then stop as `B3-live-runner` AC-28–AC-30, AC-32 and AC-54 say. (covers `B3.4`)
- **AC-30** WHEN the stop endpoint names a `running` run that already has a stop request, the API shall answer 202 and change nothing. (covers `B3.4`)
- **AC-31** IF the stop endpoint names a run that is not `running`, THEN the API shall answer 409 with a `detail` naming the run ID and its status; IF it names a malformed or unknown run ID, or a backtest, THEN 404 with `detail` `no live or signal run <run_id>` (control characters escaped). (covers `B3.4`)
- **AC-32** WHILE a `running` run has a stop request, `GET /api/v1/runs/{run_id}` and its row in `GET /api/v1/runs` shall hold `stop_requested`, the UTC time (`YYYY-MM-DDTHH:MM:SSZ`) the request was stored; every other run shall answer `stop_requested` null (D-5). (covers `B3.4`, `B3.11`)
- **AC-33** WHILE a run shown in the run viewer or in Live now has `stop_requested` set and is `running`, its status shall read `◌ Stopping…` in place of `B3-live-view` AC-10's and AC-13's, and no Stop… button shall show, until it ends and `B3-live-view` AC-14 applies. (covers `B3.4`, `BTS-1.12`)
- **AC-34** IF the stop request gets no answer or a 5xx answer, THEN the dialog shall stay open and say the run could not be stopped, is still running, and the admin can try again. (covers `B3.4`)
- **AC-35** IF the stop request gets 409, THEN the dialog shall close and the page shall show the run's ended state with no reload. (covers `B3.4`)

### The `since` summary (B3.11, D-3)

- **AC-36** WHEN `GET /api/v1/runs/{run_id}/summary` gets a valid `since` for a live or signal run, the answer shall also hold `since`: an object with `from` (the `since` value), `trades` (the number of the run's trades whose exit time is after `from`), `net_usd` (the sum of those trades' net P&L, profit plus commission and swap, 0 with none), `position` (as `B3-live-view` AC-17 gives it now), `signals` (the number of strategy signals after `from`), `orders_rejected` (the number of `rejected` order events after `from`) and `outages` (the number of terminal-lost log rows of `B3-live-events` AC-10 after `from`). (covers `B3.11`, `BTS-1.13`) *Changed after this spec was done, by B1-independent-positions AC-55 (D-10), 2026-12-17: `since` also holds `open_positions`; for a hedging run `position` is null.*
- **AC-37** WHEN the summary is asked without `since`, its `since` field shall be null. (covers `B3.11`)
- **AC-38** WHERE `since` is before the run's start, the counts of AC-36 shall count the whole run, and WHERE it is after the newest record, each count shall be 0 and `net_usd` 0. (covers `B3.11`)

### MCP and the contract (B3.4, B3.11, ARCH-5.2, D-1, D-4)

- **AC-39** WHEN an MCP client calls `list_live_runs` with no argument or with `mode` `live` or `signal`, the tool shall return the answer of `GET /api/v1/runs?running=true` (with that `mode`) and `limit` 100: each running run with its `link`, `mode`, `strategy`, `symbol`, `requester`, `position`, `terminal_off_since` and `stop_requested`, and `total`. (covers `B3.11`, `BTS-1.12`) *Changed after this spec was done, by B1-independent-positions AC-56 (D-10), 2026-12-17: each run also holds `open_positions`.*
- **AC-40** The MCP endpoint shall mark `list_live_runs` read-only and not destructive, and describe it and its `mode` argument. (covers `B3.11`)
- **AC-41** The MCP endpoint shall offer no tool that calls the start or the stop endpoint, and `contract/v1.json` shall not hold them (D-1). (covers `B3.4`, `ARCH-5.2`)
- **AC-42** The v1 contract file shall hold the summary's `since` object and the run field `stop_requested` as additions, and `contract/mcp-v1.json` the tool `list_live_runs` as an addition (`B4-api` AC-33, `B4-mcp` AC-22). (covers `B3.11`, `ARCH-5.1`)

### Access (D-6)

- **AC-43** WHERE `GET /api/v1/access` does not say that writes are allowed, the UI shall show no Start live… on Runs and no Stop… in the run viewer or on Live now, as it hides Launch (`B4-launcher` AC-46). (covers `B3.4`, `BTS-1.23`)
- **AC-44** IF a start or stop request reaches the public proxy where `PUBLIC_ACCESS` is `read-only`, empty or absent, THEN the proxy shall not pass it to `api`. (covers `B3.4`, `ARCH-6.10`)
- **AC-45** WHERE `PUBLIC_ACCESS` is `open`, Live and Signal on Launch, Start live… and Stop… shall work at `https://<PUBLIC_HOST>/` as through the SSH tunnel (`B6-open-access` AC-1, AC-2). (covers `B3.4`, `B3.11`, `ARCH-6.10`)

### Language and server

- **AC-46** The UI shall show every label, line, dialog text, status and button this spec adds in English and Russian by the language switch; account names, keys, values and API `detail` texts stay as they come. (covers `B3.11`, `B2.12`)
- **AC-47** WHEN `./deploy.sh server` has exited 0 and the EURUSD market is open, through the server's web UI the admin shall start `sample_ma_cross/eurusd_m1` from Launch in Live, land on its viewer showing `● Live`, see an MT5 order whose comment holds the run ID within 1 h, choose Stop and close all, and see `■ Stopped` with no MT5 order or position of the run left; and `list_live_runs` shall list the run while it runs. (covers `B3.4`, `B3.11`, `BTS-1.39`, `ARCH-2.5`)

### Costs in live mode (D-8)

- **AC-48** WHERE the mode is `live`, the start endpoint and `bt live start` shall not check the config's Costs: a start whose config file, `overrides` or `config` holds no `costs`, no `costs.spread_points`, or a Costs value that fails its schema or a range shall be created as AC-17 and `B3-live-runner` AC-1 say (201, or exit 0), every other field checked as before. (covers `B3.4`, `B3.11`)
- **AC-49** WHEN a run starts in mode `live`, the config in its record shall hold no `costs` key, whatever the config file, `overrides` or `config` held for it. (covers `B3.4`, `B3.11`)
- **AC-50** IF a start in mode `signal` has a config whose Costs are missing or fail their schema or a range, THEN the start shall be refused as for a backtest, by the API with 422 (AC-20) and by `bt live start` with exit 1 (`B3-live-runner` AC-2), naming the Costs field, and no run shall be created. (covers `B3.4`, `B3.11`)
- **AC-51** WHEN the admin opens Launch on a type's defaults, which give no `costs.spread_points`, presses Live, confirms with every other field valid, the summary panel shall show no problem, Start live run… shall be enabled, and the start request shall hold no `costs` key; the same shall hold for a Costs value made invalid in Backtest before switching to Live. (covers `B3.11`, `BTS-1.39`)

### A live run's Costs in Save and Rerun (D-9)

- **AC-52** WHEN `bt rerun` or `POST /api/v1/jobs` with `rerun_of` names a run of mode `live` whose record's config holds no `costs` key, the run shall be made as `B1-run-store` AC-16 and `B4-launcher` AC-22 say from the record's config with `costs` set to the bar Costs of D-9, before `--set` and `overrides` apply, so a rerun with no changes is not refused and its record's config holds the bar Costs. (covers `B3.11`, `BTS-1.40`)
- **AC-53** WHERE `bt rerun` of a run of AC-52 is given `--set costs.<field>=<value>` for a field of the bar Costs, it shall accept the field as one of the stored config (`B1-run-store` AC-25), and the new run's config shall hold that value in place of the filled one. (covers `BTS-1.40`)
- **AC-54** WHEN the admin presses Rerun in the viewer of a run of AC-52, the Launch form shall show the Costs group with the bar Costs as the run's values: spread `bar`, the other Costs fields at their schema defaults, none marked `edited`, and no problem for Costs. (covers `B3.11`, `BTS-1.40`)
- **AC-55** WHEN the admin presses Run on the rerun form of a run of AC-52 with no Costs field edited, the job's `overrides` shall hold no `costs` key, so its resolved config equals that of `rerun_of` sent with the same other `overrides` by any API caller. (covers `B3.11`, `BTS-1.40`)
- **AC-56** WHEN the admin saves a run of AC-52 with Save as config… in its viewer, the API shall answer 201, store the run's config and period with the bar Costs as its `costs` (`B4-launcher` AC-29), and rename the run (`run-origin-2026-12-13` AC-14), whose record's config shall still hold no `costs` key (AC-49). (covers `B3.11`, `BTS-1.40`)
- **AC-57** WHERE a run's record config holds a `costs` key (a signal run, a backtest, a live run stored before D-8), Rerun in the UI, `bt rerun`, `rerun_of` and Save as config… in its viewer shall use those Costs, unchanged. (covers `B3.11`, `BTS-1.40`)

## 6. Edge cases

- 6.1 Launch opened on Live while the terminal is down → the panel and check say so (AC-13); Start live run… stays enabled, and a start answers 503 (AC-22) or 422 if the terminal comes back on another account.
- 6.2 The account turns non-demo between opening Launch and Start → the start's own check refuses it with 422 (AC-21); the form's check is a preview.
- 6.3 A signal run on a non-demo or netting account → allowed (`B3-live-runner` AC-7); the account check row shows only in Live (AC-7).
- 6.4 Two tabs confirm Start on the same values → two runs, each with its own ID and positions (3.7, `B3-live-runner` 6.6).
- 6.5 A run started from defaults → listed with no strategy name (`-`), as jobs from a whole config (`B4-launcher` D-2); Live now shows it under its type.
- 6.6 Stop pressed while the `live` service is down → 202 and `◌ Stopping…`; the run stops when the service is back, before it trades again (`B3-live-runner` AC-54).
- 6.7 Stop and close all while the market is closed → the closes fail, the run ends `stopped` with what it left recorded (`B3-live-runner` AC-32, 6.7); the Log tab shows the rows.
- 6.8 The run ends on its own (failed) after Stopping showed → `✕ Failed` with its error strip (`B3-live-view` AC-14, AC-15).
- 6.9 Rerun in a live or signal run's viewer → the Backtest form filled from the run's config, its period from its start to its last stored bar (3.5); for a live run, Costs show the bar Costs and Run needs no extra input (AC-54); a signal run's Costs are its own (AC-57). `bt rerun` and `rerun_of` of a live run use the same bar Costs (AC-52), and `--set costs.spread_points=10` replaces `bar` (AC-53).
- 6.10 Save as config… with Live pressed → stores the form's values with the period and the Costs the form holds, hidden but kept (AC-3, `B4-launcher` AC-28); with no spread set (a type's defaults), 422 naming `costs.spread_points`, shown in the dialog, and Backtest shows the field. Only a live run's Save fills the bar Costs (AC-56).
- 6.11 A run started from the CLI → stoppable from the UI, and the reverse; both act on the same run state (D-1).
- 6.12 More than 100 running runs → `list_live_runs` returns the first 100 and `total` (AC-39).
- 6.13 `since` on a stopped or failed live run → answered as AC-36, `position` null (`B3-live-view` AC-17).
- 6.14 A `since` without `Z` or in another format → 422 naming `since` (`B4-api` AC-38).
- 6.15 A config file with valid Costs started in Live, from the UI or `bt live start` → starts; its record holds no Costs (AC-48, AC-49).
- 6.16 A config file with invalid Costs (`spread_points` -1, `"abc"`, or `min_spread_points` above 0 with an integer spread) → starts in Live (AC-48); in Signal, 422 or exit 1 naming the field (AC-50).
- 6.17 A Live start whose body still holds `costs` (a hand-made request, an older page) → the Costs are ignored and not stored (AC-48, AC-49).
- 6.18 A live run stored before D-8, its record holding the config's Costs → Save and Rerun use those Costs (AC-57).
- 6.19 `rerun_of` a live run with `overrides` `{"costs": null}` → the bar Costs are removed from the base and the rerun is refused with 422 naming `costs` (`B4-launcher` AC-25, AC-50).
- 6.20 A rerun of a live run that sets `costs.min_spread_points` 2 → accepted, as with any `bar` spread (`B1-costs-margin`).
- 6.21 Save as config… on the job page of a rerun of a live run → the job's config already holds the bar Costs (AC-52), saved as `B4-launcher` AC-29 says.
- 6.22 The broker charges commission → the bar Costs hold none; the admin enters it in the rerun form or with `--set` (D-9).

## 7. Non-functional requirements

- 7.1 Load on the terminal: one MT5 account read per Launch open in Live or Signal (AC-12), and the reads `bt live start` makes per start (ARCH-3.6); the `since` summary reads only the run folder.
- 7.2 Performance: the start answers within 35 s **[P]** (the checks, then up to 30 s for the `live` service); the stop within 2 s **[P]**.
- 7.3 Safety: orders reach MT5 only on the demo account, checked at start by the API as by the CLI (AC-21), and later by the run and the bridge (`B3-live-runner` 7.1). The assistant has no path to start or stop a run (AC-41).
- 7.4 Accessibility: the dialogs trap focus and are reachable by keyboard; `◌ Stopping…` sits in the status's polite live region (`B3-live-view` 7.3); the account check reads by text, not colour alone.
- 7.5 Observability: each start and stop through the API logs one JSON line with the run ID, mode, requester and the keep-positions choice.

## 8. Inputs (provenance)

- 8.1 Type schemas, configs, tiers, the Launch form and its rules — [reused: `B4-launcher`, `B6-open-access`, `GET /api/v1/strategy-types`, `GET /api/v1/strategies`]
- 8.2 Run creation, start checks, stop requests and the `live` service — [reused: `B3-live-runner` AC-1–AC-9, AC-28–AC-32, AC-53, AC-54, D-2]
- 8.3 Send-signals choice — [reused: `B3-live-events` AC-14–AC-16, D-2]
- 8.4 Account server, login, trade mode and margin mode for the form's check — [external: MT5 via the bridge, one account read per Launch open in Live or Signal]
- 8.5 Account balance and equity for the panel — [external: MT5 via the bridge, in the same account read as 8.4]
- 8.6 Start checks — [external: MT5 via the bridge, the account read `bt live start` makes, per start]
- 8.7 Running runs, their position, terminal state and links — [reused: `B3-live-view` AC-17, AC-28, AC-29, run index]
- 8.8 Trades, signals, order events and log rows for `since` — [deterministic: the run folder]
- 8.9 UI design — [reused: `backtester/web/DESIGN.md`, the Launch, LaunchLiveDark, RunViewerLive, RunViewerPhoneLive and Runs artboards; changed by D-2]
- 8.10 The bar Costs for a live run's Save and Rerun — [deterministic: the Costs schema's defaults, `B1-costs-margin`]
- 8.11 Each M1 bar's spread for a rerun with the bar Costs, as any `bar` backtest reads it — [reused: `B1-market-data`, `B1-costs-margin`]

## 9. Untrusted inputs

- 9.1 Form values, `config`, `overrides` and the start's mode and send-signals fields — validated by the type's strict schema and ranges, and closed value lists, as `B4-launcher` 9.1 validates a job's; never run.
- 9.2 Run IDs in the stop path and `since` — checked against the run ID format and the UTC time format before any read; `X-Requester` against `^[a-z0-9_-]{1,64}$` (`B4-mcp` AC-9).
- 9.3 MT5 strings (account server, refusal reasons, terminal errors) — shown as text with control characters escaped, never as markup; data, never instructions.

## 10. Decisions

- **D-1** Starting and stopping a live or signal run are two `api` endpoints for the web UI, outside the v1 contract and MCP (as saving a config, `B4-launcher` D-5). They act on the same run state as `bt live start|stop`, with the same checks, waits and results, so the CLI and the UI start and stop the same runs (`B3-live-runner` D-2). Why: B3.4 asks for the UI and the CLI, and ARCH-5.2 keeps both actions away from `agents`. Rejected: the endpoints in the v1 contract — `agents` would have a documented way to start runs; an MCP tool — ARCH-5.2 forbids it.
- **D-2** In Live and Signal the form keeps the config's account (balance, leverage) as the run's sizing account (`B3-live-runner` D-6); Costs stay editable for Signal and become one read-only row for Live; a read-only Demo account group shows the account and, for Live, the demo and hedging check. The Demo account now panel shows the terminal state, the account, its balance and equity as MT5 reports them when Launch opens, and the running runs. The bridge's account read adds balance and equity (founder, 2026-12-14). `implement` updates `DESIGN.md` (Launch: the Live rows for balance and leverage, costs, and the panel). Why: the design's "balance · leverage from MT5" contradicts `B3-live-runner` D-6, and a signal run fills with the config's costs (`B3-live-runner` D-4); the account's equity now is one read the panel already makes. Rejected: the design's rows as drawn — the form would show a balance the run does not size from; dropping the panel's equity — `B3-live-view` D-3 dropped a stored curve, not a current value.
- **D-3** **[P]** The summary's `since` (`B4-api` D-3) adds one object of counts and sums after that time — trades closed and their net P&L, the open position now, strategy signals, rejected orders and terminal outages — all from the run folder; the rows behind them stay with `get_trades` and the run's tables. It is an addition to the v1 contract, which `implement` rewrites (ARCH-5.1). Why: the morning brief needs a few numbers per run, and every number must come from a stored result. Rejected: lists of the trades, signals and log rows since then — long answers for a brief; a separate endpoint — `B4-api` D-3 put it on the summary.
- **D-4** **[P]** MCP gains one read tool, `list_live_runs`, answering from `GET /api/v1/runs?running=true` (main-spec 4.7.3); `get_run_summary` with `since` returns D-3's object. It is an addition to `contract/mcp-v1.json` (`B4-mcp` D-4). Why: one task-shaped call for the running runs with their position, terminal state and links. Rejected: a `running` argument on `find_runs` — the assistant would have to know two filters to find what is live.
- **D-5** **[P]** The stop endpoint answers 202 once the stop request is stored, and the run's `stop_requested` time (an addition to the v1 contract) shows the run as `◌ Stopping…` until it ends; the end reaches the page through the update stream (`B3-live-view` D-1). Why: a stop can take minutes when MT5 hangs (`B3-live-runner` follow-up 3.3), longer than an HTTP request should wait, and the state must survive a reload. Rejected: waiting for the run's end in the request — a request open for up to 190 s through the proxy; no stopping state — the admin cannot tell a stop in progress from a lost click.
- **D-6** **[P]** `PUBLIC_ACCESS=open` exposes Live, Signal, Start and Stop like every other write; `read-only` hides and blocks them. This settles `B6-open-access` 3.2. Why: the founder chose open to mean "as through the tunnel" (`B6-open-access` 1.2), and every order goes to the demo account only (ARCH-7.2). Risk accepted: anyone with the address can start runs on the demo account, and each run loads the single terminal. Rejected: live controls through the tunnel only, even when open — a second rule on top of the switch.
- **D-7** **[P]** A run from the UI warms up from 90 days before its start, as `bt live start` does by default, and keeps its name by the job rules (a config's name with overrides, none from a type's defaults, `B4-launcher` D-2). Why: the form stays as for a backtest, and no strategy type declares a warm-up length (`B3-live-runner` D-5). Rejected: a warm-up field in the form — one more field nobody has needed yet (3.2).
- **D-8** A live-mode start neither checks nor stores Costs, in the API and in `bt live start` alike (D-1): whatever the config file, `overrides` or `config` holds for `costs`, present, missing or invalid, the run starts if every other check passes, and its record's config holds no `costs`. The UI leaves Costs out of a Live request and out of its Live checks. A signal run still needs valid Costs, as a backtest does (`B3-live-runner` D-4). This changes `B3-live-runner` AC-2 (founder, 2026-12-15). Why: a live run pays the broker's real spread and commission, so its config's Costs are never used, and Live hides them (AC-6): no strategy type gives `costs.spread_points` a default, so a Live start of a type's defaults was refused for a field the admin cannot see (plan R2.1). Rejected: keeping valid Costs and dropping invalid ones — what the record holds would depend on whether an unused field was valid; filling zeros — a rerun of the live run would backtest with no spread and overstate profit; checking Costs in Live — Start disabled by fields Live does not show.

- **D-9** A rerun and a Save as config… of a run of mode `live` whose record's config holds no `costs` key use that config with `costs` set to the bar Costs: `{"spread_points": "bar", "min_spread_points": 0, "commission_per_lot": 0.0, "slippage_points": 0}`, `bar` for the spread and every other field at its schema default. The server fills the base of every rerun, `bt rerun` and `rerun_of` alike (so every API caller, the assistant included), before `--set` and `overrides` apply; the UI fills the same Costs where it builds a config from the run's record (the rerun form's base, the run viewer's save). A run whose record holds Costs (a signal run, a backtest, a live run stored before D-8) keeps them. The record never changes: a live run's record holds no `costs` (AC-49), also after a save renames it. This changes `B1-run-store` AC-16, AC-25; `B4-launcher` AC-20, AC-21, AC-22, AC-29; `run-origin-2026-12-13` AC-14; and 6.9, where Rerun asked for the spread (founder, 2026-12-15). Why: each M1 bar's spread is what MT5 quoted, the nearest a backtest gets to the spread the live run paid, so Save and Rerun work with no input and a rerun compares with what the run did. Risk accepted: commission and slippage are 0 until the admin sets them (6.22). Rejected: Costs left empty — Save as config… is refused (plan R3.2) and Rerun needs a value to guess; filling in the UI only — `bt rerun` and `rerun_of` would fail where the UI works; the API serving the filled config — a new field in the v1 contract for a constant; filling every live run — reruns of live runs stored before D-8 would change; the bar Costs in the record — D-8 keeps unused Costs out of it.

## 11. Open questions

_None._
