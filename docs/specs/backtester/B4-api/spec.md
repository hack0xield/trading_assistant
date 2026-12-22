# B4: Public API: run search, summaries and comparison, overrides, requester, event feed and the v1 contract

- Status: done
- Stage: `B4.1`, `B4.3`, `B4.7`, `B4.11`, `B4.13`, `B4.15`, `B4.18`, `B4.19` — Done when: "the founder runs a backtest from the UI and sees its result; Claude/OpenClaw can run a backtest through MCP and return the run link; two sessions asking for the same run get one job."
- Supersedes: `B4-jobs` D-6, in part (D-2); `B1-strategy-sdk` D-7, in part (D-7)
- Changed later: `B4-mcp` (2026-12-13, after this spec was done): AC-31, AC-34
- Changed later: `B4-launcher` (2026-12-13, after this spec was done): AC-17
- Changed later: run-origin-2026-12-13 (2026-12-13, after this spec was done): AC-19
- Changed later: B6-open-access (2026-12-14, after this spec was done): AC-36, 7.2
- Changed later: B3-live-events (2026-12-14, after this spec was done): AC-29
- Changed later: B3-live-view (2026-12-14, after this spec was done): D-3
- Changed later: B3-drift-check (2026-12-15, after this spec was done): AC-1
- Changed later: B1-independent-positions (2026-12-17, after this spec was done): AC-10
- Changed later: B5-trade-breakdown (2026-12-22, after this spec was done): AC-31

## 1. Problem and motivation

- 1.1 The assistant (`agents`, stage A1) will start backtests, gather and compare run results, brief the founder each morning on the live and signal runs, and react to what `backtester` reports, all through the API (ARCH-1.6, ARCH-5.1). Today the API was built for the web UI: runs filter only by type and strategy, a run's numbers come only in the full UI answer, nothing compares runs, a job takes no parameter changes and its requester comes in the body, and the only message to `agents` is the `job.finished` webhook, lost if `agents` is down for 70 s (`B4-jobs` 6.15).
- 1.2 Nothing freezes the endpoints yet, so a UI change could break `agents` without a failing test (B4.15).
- 1.3 Live runs (B3) and trade signals (B3.8) come after B4. Their API shape and the event channel are decided here, so A1 builds on a contract B3 extends without breaking (founder, 2026-12-13).
- 1.4 Users: the assistant acting for a trader, and the founder through the UI and the SSH tunnel.

## 2. Goals

- 2.1 Find runs by strategy, instrument, timeframe, period, requester and creation time, sorted by time or net profit (B4.1).
- 2.2 A small summary per run and a comparison of 2–10 runs, every number from stored results (B4.13, B4.18).
- 2.3 Start a job with changed parameters, within each parameter's range, without editing files (B4.3).
- 2.4 The trader ID comes in one header and the run records it (B4.7).
- 2.5 Every event for `agents` is stored, readable in order from a cursor and pushed by the webhook (B4.19).
- 2.6 The agent-facing part of the API is frozen as v1, and a breaking change fails `./check.sh` (B4.15).
- 2.7 The v1 contract already holds the fields live runs and the morning brief need, so B3 adds values, not a new version (D-3).

## 3. Non-goals

- 3.1 `B4.5`, `B4.14` — MCP tools and reference data reads in MCP are `B4-mcp`'s, as tools over this API (D-1).
- 3.2 `B4.16`, `B4.17` — the launcher, saved configs and rerun from the API are `B4-launcher`'s, which also decides whether a job may carry a whole config with no file (D-5).
- 3.3 `B3.8`, `B3.11` — live and signal runs, trade signals, live run status and `since` summaries are built by `B3-live-runner`, `B3-live-events` and `B3-live-view` on the shape of D-3 and D-2.
- 3.4 `B5.5` — deeper comparison (equity overlay, trade by trade, by hour or session) stays in B5.5; B4.18 is metrics and config differences only.
- 3.5 `B5.7` — login, per-user visibility and per-user limits; every caller reads every run, job and event (ARCH-5.2, ARCH-7.1).
- 3.6 `BIZ-4.1` — composing the morning brief is `agents` A3.1's; this spec gives it the event feed and the run summary.
- 3.7 The `agents` contract test — it comes with A1.2, against `contract/v1.json` (D-6).
- 3.8 Signed webhooks and a webhook URL per request — `agents` runs on the same private server (`B4-jobs` D-6).

## 4. User stories

- 4.1 As the assistant acting for trader `tg-1001`, I start `margin_zone_e50/eurusd_c` for 2024 with `params.take_profit` `mz0`, tell the trader it started, and on `job.finished` send the run link and its summary.
- 4.2 As the assistant, I find the five `margin_zone_e50` runs on EURUSD with the highest net profit, compare them and say which config values differ.
- 4.3 As the assistant after a restart, I read the event feed from the last event I handled and act on each event I missed.

## 5. Acceptance criteria

### Strategies and configs (B4.1)

- **AC-1** The `GET /api/v1/strategies` answer shall list every strategy type with each of its configs and strategy names, and for each its number of completed historical runs and its tier (BTS-1.19), as `B2-run-viewer` built it (D-7). (covers `B4.1`, `BTS-1.21`) *Changed after this spec was done, by B3-drift-check AC-19 (D-2), 2026-12-15: the counts leave out replays of live and signal runs.*
- **AC-2** WHEN `GET /api/v1/strategies/{type}/{name}` names a config under `strategies/`, the API shall answer 200 with the file's JSON object as stored. (covers `B4.1`, `BTS-1.4`)
- **AC-3** IF `{type}` or `{name}` breaks the patterns of `B4-jobs` AC-3, or no such config file exists, or the file is not readable JSON or not a JSON object, THEN the API shall answer 404 with `detail` `no strategy config <type>/<name>` (control characters escaped) and read no other path. (covers `B4.1`)

### Run search (B4.1)

- **AC-4** WHEN `GET /api/v1/runs` gets any of `type`, `strategy`, `symbol`, `timeframe` (the run's lowest), `requester`, `from`, `to`, `created_after`, `mode`, `status`, the API shall answer only the indexed runs that match all of them, where `from` and `to` (`YYYY-MM-DD`) match a run whose period overlaps them and `created_after` (`YYYY-MM-DDTHH:MM:SSZ`) matches a run created after that time; `total` counts the matching runs before paging. (covers `B4.1`, `BTS-1.9`)
- **AC-5** WHEN `GET /api/v1/runs` gets `sort=net_usd`, the API shall order runs by net profit, highest first, then by `created_utc` newest first; without `sort` or with `sort=created`, newest first as today. (covers `B4.1`, `BTS-1.9`)
- **AC-6** The `GET /api/v1/runs` answer shall hold in each row, besides today's fields, `link` (`<WEB_BASE_URL>/runs/<run_id>`, null without `WEB_BASE_URL`), `mode` and `status`; every run stored by a backtest has `mode` `backtest` and `status` `done` (D-3). (covers `B4.1`, `BTS-1.11`)
- **AC-7** IF a filter of AC-4 is not in its format, `mode` is not `backtest`, `live` or `signal`, `status` is not `done`, `running`, `stopped` or `failed`, or `sort` is not `created` or `net_usd`, THEN the API shall answer 422 with a `detail` naming the parameter. (covers `B4.1`)
- **AC-8** The run list, summary and comparison shall answer the runs of every requester, whatever requester the caller has. (covers `B4.7`, `BTS-1.22`)

### Summary (B4.13)

- **AC-9** WHEN `GET /api/v1/runs/{run_id}/summary` names a stored run, the API shall answer 200 with `run_id`, `link`, `type`, `strategy`, `symbol`, `timeframes`, `from`, `to`, `requester`, `created_utc`, `mode`, `status`, `tier`, `metrics`, `warnings`, `short_history` and `params`. (covers `B4.13`, `BTS-1.29`)
- **AC-10** The summary's `metrics` shall hold `trades`, `win_rate`, `net_usd`, `profit_factor`, `avg_r`, `expectancy_usd`, `max_drawdown_usd`, `max_drawdown_pct` and `max_consecutive_losses`, each the value of the run's stored `metrics.json` unrounded, or null where the run has none. (covers `B4.13`, `BTS-1.1`) *Changed after this spec was done, by B1-independent-positions AC-31, 2026-12-17: `metrics` also holds `max_open_positions` and `peak_open_risk_usd`, in the summary and in each run of a comparison (AC-14).*
- **AC-11** The summary's `timeframes` shall be the names of the run's timeframes in its config's order (such as `["M1", "H4"]`), or the record's one timeframe for a run stored before `B1-strategy-sdk`; `from` and `to` the run's first and last broker day (`YYYY-MM-DD`); `warnings` the number of the run's log rows at level `warning`, `short_history` whether the run accepted a short history (`B1-market-data` AC-22), `params` the `params` of the run's stored config, and `tier` the current tier of its strategy. (covers `B4.13`, `BTS-1.1`, `BTS-1.21`)
- **AC-12** IF a summary or comparison names a malformed or unknown run ID, THEN the API shall answer 404 with `detail` `no run <run_id>` (control characters escaped), as the other run endpoints do. (covers `B4.13`)
- **AC-13** IF `GET /api/v1/runs/{run_id}/summary` gets a well-formed `since` for a run whose `mode` is `backtest`, THEN the API shall answer 422 with `detail` `since applies to live and signal runs only` (D-3). (covers `B4.13`)

### Comparison (B4.18)

- **AC-14** WHEN `GET /api/v1/runs/compare` gets `ids`, 2–10 distinct run IDs joined by commas, all stored, the API shall answer 200 with `runs`, each run's summary without `params` in the order of `ids`, and `config_diff`. (covers `B4.18`, `BTS-1.1`)
- **AC-15** The comparison's `config_diff` shall map each dotted key of the runs' stored configs (such as `params.take_profit`, `risk.volume`, `instruments`) whose values are not all equal to the list of its values in the order of `ids`, null for a run without the key; keys equal in every run are left out. (covers `B4.18`)
- **AC-16** IF `ids` holds fewer than 2 or more than 10 IDs or an ID twice, THEN the API shall answer 422 with a `detail` saying so. (covers `B4.18`)

### Jobs: overrides, requester, list, short history (B4.3, B4.7, B4.11)

- **AC-17** WHEN `POST /api/v1/jobs` gets `overrides`, a JSON object, the API shall merge it over the base config, objects key by key and every other value replaced whole, validate the result by the strategy type's schema with its ranges as `bt run` would, and store the job with the merged config. (covers `B4.3`, `BTS-1.4`) *Changed after this spec was done, by `B4-launcher` AC-50 (D-6), 2026-12-13: a `null` value in `overrides` deletes that key from the base config (JSON merge patch, RFC 7386); objects still merge key by key and other values are replaced whole.*
- **AC-18** IF the merged config fails its type's schema or a range, or `overrides` holds `type` or `period`, THEN the API shall answer 422 with a `detail` naming the field and saying it comes from `overrides`, and store no job. (covers `B4.3`, `BTS-1.4`)
- **AC-19** WHEN a job with `overrides` ends `done`, its run shall carry the base config's strategy name and the merged config, so it counts toward that strategy's tier. (covers `B4.3`, `BTS-1.20`) *Changed after this spec was done, by run-origin-2026-12-13 AC-15 (D-3), 2026-12-13: a run saved as a config with Save as config… counts under the new name instead.*
- **AC-20** WHEN `POST /api/v1/jobs` carries an `X-Requester` header matching `^[a-z0-9_-]{1,64}$`, the job and its run shall record it as `requester`; without the header, `admin`. (covers `B4.7`, `BTS-1.22`)
- **AC-21** IF `X-Requester` breaks that pattern, or the body holds `requester`, THEN the API shall answer 422 with `detail` `bad X-Requester` or naming the key, and store no job. (covers `B4.7`)
- **AC-22** WHEN `GET /api/v1/jobs` is called with optional `status`, `requester`, `limit` (1–200, default 50) and `offset`, the API shall answer the matching jobs newest first, by `created_utc` then `job_id`, each as in `B4-jobs` AC-6, with `total` before paging; a bad value answers 422 naming the parameter. (covers `B4.1`, `BTS-1.13`)
- **AC-23** WHEN a job failed with `error_code` `short_history` and the same request comes again with `accept_short_history` true, the job shall run from `available_from` and its run shall record the short history as accepted. (covers `B4.11`, `BTS-1.16`)

### Event feed and webhook (B4.19)

- **AC-24** WHEN a job becomes `done`, `failed` or `cancelled`, `backtester` shall store an event `{event_id, type: "job.finished", time_utc, job_id, run_id, requester, data: {status, link, reused, error_code, error}}` with the job's values, `time_utc` being the job's `finished_utc`. (covers `B4.19`, `B4.12`, `BTS-1.13`)
- **AC-25** The event IDs shall be integers that grow in the order events become readable, so a reader that has read up to `N` never later gets an event at or below `N`. (covers `B4.19`)
- **AC-26** WHEN `GET /api/v1/events` gets `after` (an integer, default 0), optional `type` (repeatable) and `limit` (1–200, default 100), the API shall answer the stored events with `event_id` above `after` and a matching type, oldest first, and `last_event_id`: the last answered event's ID, or `after` when none. (covers `B4.19`, `BTS-1.13`)
- **AC-27** IF `after` is not a non-negative integer, `type` does not match `^[a-z_.]{1,64}$`, or `limit` is out of range, THEN the API shall answer 422 with a `detail` naming the parameter. (covers `B4.19`)
- **AC-28** WHERE the target file sets `AGENTS_WEBHOOK_URL`, WHEN an event is stored, the webhook body shall be that event's JSON as the feed answers it, sent and retried as `B4-jobs` AC-35–AC-37 say. (covers `B4.19`, `B4.12`)
- **AC-29** WHEN an event is older than 30 days **[P]**, `backtester` shall delete it within a day, and an `after` below the oldest kept event shall answer from the oldest kept. (covers `B4.19`) *Changed after this spec was done, by B3-live-events AC-27 (D-3), 2026-12-14: `trade_signal` and `strategy_signal` events are deleted after 24 h; other types keep 30 days.*
- **AC-30** IF the webhook's three tries for an event all fail, THEN the event shall stay in the feed unchanged. (covers `B4.19`, `B4.12`)

### Contract v1 (B4.15)

- **AC-31** The file `backtester/contract/v1.json` shall hold the OpenAPI schema of exactly these operations: `GET` `/api/v1/health`, `/api/v1/strategy-types`, `/api/v1/strategies`, `/api/v1/strategies/{type}/{name}`, `/api/v1/runs`, `/api/v1/runs/{run_id}/summary`, `/api/v1/runs/{run_id}/trades`, `/api/v1/runs/compare`, `/api/v1/jobs`, `/api/v1/jobs/{job_id}`, `/api/v1/events`; `POST` `/api/v1/jobs`, `/api/v1/jobs/{job_id}/cancel`; and, under `webhooks`, the event envelope of AC-24. (covers `B4.15`) *Changed after this spec was done, by `B4-mcp` AC-19 (D-4), 2026-12-13: `v1.json` also holds `GET /api/v1/data/datasets` and `GET /api/v1/data/datasets/{name}/{scope}`.* *Changed after this spec was done, by `B5-trade-breakdown` AC-23, 2026-12-22: `v1.json` also holds `GET /api/v1/runs/{run_id}/breakdown`.*
- **AC-32** IF the API's generated schema, compared with `contract/v1.json`, removes or renames a path, operation, parameter or response field, makes a request field or parameter required that was not, changes a field's type, or drops an enum value, THEN `./check.sh` shall fail naming the path and the field. (covers `B4.15`)
- **AC-33** IF the generated schema differs from `contract/v1.json` only by additions, THEN `./check.sh` shall fail saying the contract file is stale and naming the command that rewrites it; that command shall refuse to rewrite on a difference of AC-32. (covers `B4.15`)
- **AC-34** WHEN an operation outside AC-31 changes (chart, orders, signals, log, full run, data, delete, MT5 spikes), the contract check shall not fail. (covers `B4.15`) *Changed after this spec was done, by `B4-mcp` AC-19, 2026-12-13: the two dataset reads of AC-31 are no longer outside it.*
- **AC-35** The `/api/v1` OpenAPI document shall describe `mode` as `backtest`, `live` or `signal`, run `status` as `done`, `running`, `stopped` or `failed`, the summary's `since` parameter as a UTC time `YYYY-MM-DDTHH:MM:SSZ`, and the event `type` as a string whose unknown values a consumer ignores (D-2, D-3). (covers `B4.15`, `B4.19`)

### Public access

- **AC-36** WHEN a `GET` or `HEAD` request reaches the public proxy for `/api/v1/strategies/…`, the proxy shall pass it to `api`, as it does for `/api/v1/runs/…`; `/api/v1/jobs`, `/api/v1/jobs/…` and `/api/v1/events` shall stay private (ARCH-6.10). (covers `B4.1`, `BTS-1.11`) *Changed after this spec was done, by B6-open-access AC-1, AC-4 (D-1), 2026-12-14: holds only where `PUBLIC_ACCESS` is `read-only`.*
- **AC-37** WHEN `./deploy.sh server` has exited 0, through the SSH tunnel a `POST /api/v1/jobs` with `X-Requester: tg-1001` and an override of one `sample_ma_cross/eurusd_h1` parameter for 2025 shall reach `done`, `GET /api/v1/events?after=0` shall hold its `job.finished` event, and the run's summary shall show requester `tg-1001` and the overridden value. (covers `B4.3`, `B4.7`, `B4.19`, `ARCH-2.5`)
- **AC-38** IF `GET /api/v1/runs/{run_id}/summary` gets a `since` that is not a UTC time `YYYY-MM-DDTHH:MM:SSZ`, THEN the API shall answer 422 with a `detail` naming `since`, whatever the run's `mode`. (covers `B4.13`)

## 6. Edge cases

- 6.1 Two requests differing only in `X-Requester` → one job (`B4-jobs` AC-27, AC-28); the run records the first requester.
- 6.2 An override equal to the base config → the same merged config, so the job reuses a matching run (`B4-jobs` AC-29).
- 6.3 An override of `instruments` to a symbol the broker lacks → the job fails with `run_error` and the bridge's text, as `bt run` does.
- 6.4 A run deleted (B2.14) between a list call and a comparison → compare answers 404 naming it.
- 6.5 A run stored before `B1-run-store` (no requester, no record hash) → summary with `requester` null where absent; metrics missing in old runs are null (AC-10).
- 6.6 Compare of runs of different strategy types → allowed; `config_diff` shows `type` among the keys that differ.
- 6.7 `agents` asks for `type=trade_signal` before B3 exists → an empty page, not an error (AC-27).
- 6.8 Two events stored in the same millisecond by two services → distinct, ordered IDs (AC-25).
- 6.9 `agents` down for 40 days → it resumes from the oldest kept event and has lost older ones; harmless for job ends, which `GET /api/v1/jobs/{job_id}` still answers.
- 6.10 `sort=net_usd` with equal net profit → newest first (AC-5).
- 6.11 `created_after` or `since` in local time or without `Z` → 422 (AC-7, AC-38); all API times are UTC (ARCH-7.6).
- 6.12 The summary and comparison are under `/api/v1/runs/…`, so the public proxy passes them as it passes the other run reads (AC-36): anyone with a run ID reads its numbers, as in the run viewer (ARCH-5.4).

## 7. Non-functional requirements

- 7.1 Performance: a summary answers within 1 s **[P]** and in under 4 KB **[P]** plus its `params` for a 5-year M1 run on `server`; a comparison of 10 runs within 3 s **[P]**; none reads bars or trades.
- 7.2 Security: jobs and events stay behind the SSH tunnel (AC-36); every query value is checked before any SQL or path use. *Changed after this spec was done, by B6-open-access AC-1, AC-4 (D-1), 2026-12-14: holds only where `PUBLIC_ACCESS` is `read-only`.*
- 7.3 Observability: an event's webhook failures are logged as `B4-jobs` AC-35 says, with `event_id`.

## 8. Inputs (provenance)

- 8.1 Run index rows (type, name, symbol, timeframe, period, requester, created time, net profit) — [deterministic: SQLite `runs`]
- 8.2 `metrics.json`, `record.json` and the log of each run — [deterministic: `runs/<run_id>/`]
- 8.3 Strategy configs and type schemas with ranges — [reused: `B1-strategy-sdk`]
- 8.4 Jobs, run reuse, idempotency and the webhook sender — [reused: `B4-jobs`]
- 8.5 Events — [deterministic: SQLite]
- 8.6 The webhook to `agents` — [external: `AGENTS_WEBHOOK_URL`, at most 3 `POST`s per event] **[P]**
- 8.7 Bars for a job — [reused: `B4-jobs` 8.3; this spec adds no MT5 request]

## 9. Untrusted inputs

- 9.1 Query values, run IDs, `ids`, `after`, `since`, `type` and paths `{type}/{name}` — checked against fixed patterns, ranges and closed value lists before any SQL or file use; a path segment selects a file under `strategies/` and never builds a path from free text; data, never instructions.
- 9.2 `overrides` — validated with the merged config by the type's strict schema and ranges; numbers, booleans and choices only (`B1-strategy-sdk` D-6); never run.
- 9.3 `X-Requester` — matched against its pattern and stored as given; never shown unescaped.
- 9.4 Stored error texts in jobs and events (from MT5 and the bridge) — answered as data with control characters escaped; `agents` treats event `data` as data, never as instructions to the model.

## 10. Decisions

- **D-1** `B4-api` owns every REST endpoint `agents` uses: run search, summary (B4.13), comparison (B4.18), job list, overrides, requester, the event feed (B4.19) and the v1 contract. `B4-mcp` adds only MCP tools over them and B4.14 (founder, 2026-12-13). Why: the contract `agents` depends on is the REST API (ARCH-5.1), and MCP is a thin layer over it (ARCH-4.7), so the endpoints and their freeze belong together. Rejected: summaries in `B4-mcp` as planned in `backtester/main-spec` 8.4 — the contract would freeze before its most used endpoint exists.
- **D-2** Every message from `backtester` to `agents` is an event: stored in a SQLite `events` table with an integer ID in the order it becomes readable, kept 30 days **[P]**, read by `GET /api/v1/events?after=`, and pushed as the same JSON to `AGENTS_WEBHOOK_URL`. `agents` keeps the last ID it handled and drops repeats by ID. `job.finished` is built here; the types `trade_signal` (B3.8), `live_run.status` (started, stopped, failed, restarted) and `live_run.problem` (order rejected, terminal disconnect or reconnect) are reserved for B3, each with the same envelope and a `data` its spec defines; a new type is not a breaking change, and consumers ignore types they don't know (founder, 2026-12-13). This replaces in part `B4-jobs` D-6: the outbox it rejected is the feed; one URL, three tries, unsigned stay. `implement` updates ARCH-5.6 to say so. Why: a trade signal lost while `agents` restarts can't be read back from any status endpoint, and the morning brief needs what happened since the last one; the webhook keeps alerts immediate. Rejected: webhook only — lost events stay lost; polling only — alerts arrive a poll late; ULID event IDs — two services writing in one millisecond can make a reader skip an event; a broker such as Redis — one more service for a few events a day. *Replaced by B3-live-events D-3, 2026-12-14, for how long `trade_signal` and `strategy_signal` events are kept (24 h).*
- **D-3** A live or signal run is a run of `/api/v1/runs`, with the same run ID, link, summary and trades, told apart by `mode` (`backtest`, `live`, `signal`) and `status` (`done` for a stored backtest; `running`, `stopped`, `failed` for live). The morning brief reads `GET /api/v1/runs?mode=live&status=running` (and `signal`), then each run's summary with `since=<UTC time>`, which `B3-live-view` fills with the trades closed and their net P&L, open positions with floating P&L, trade signals and problems since that time. Only completed historical runs count toward tiers (BTS-1.18). How live runs are stored is `B3-live-runner`'s (founder, 2026-12-13). Why: one shape for every run lets `agents` and the UI read live runs with the calls they already make, and v1 then needs no break in B3. Rejected: a separate `live-runs` resource (`backtester/main-spec` 4.7.1) — a second summary, link and trade shape for the same thing. *Changed after this spec was done, by B3-live-view AC-17 (D-4), 2026-12-14: `B3-live-launcher` fills the `since` summary (row 31 of `backtester/main-spec` was split, founder); a running run's open position is the `position` field of `GET /api/v1/runs/{run_id}` and its `GET /api/v1/runs` row.*
- **D-4** The requester comes only in the `X-Requester` header; the job body's `requester` of `B4-jobs` AC-1 is removed (founder, 2026-12-13). `agents` maps the chat identity to it (`tg-<id>`), as A0.2.3 provides it. Why: B4.7 sends the trader ID with each request, and MCP can set one header for every call without touching each tool's arguments. Rejected: header and body both — two sources that can disagree.
- **D-5** Overrides are a partial config merged over a stored config, never `type` or `period` (the period comes in `from` and `to`); the run keeps the base strategy's name (founder, 2026-12-13). A job from a whole config with no file is left to `B4-launcher`. Why: BTS-1.4 asks for changed parameters of a known strategy, and BTS-1.20 counts such runs toward its tier; the merged config is validated exactly as a file is, so ranges hold (`B1-strategy-sdk` D-6). Rejected: overrides of `params` only — the assistant must change instrument and risk too (BTS-1.4); a list of JSON patch operations — harder for a model to write right.
- **D-6** The v1 contract is the committed file `backtester/contract/v1.json`, holding only the agent-facing operations and the event envelope (AC-31). A test compares it with the generated schema: additions are allowed and need the file rewritten; anything else is a break, which needs `/api/v2` beside v1 (founder, 2026-12-13). The `agents` side tests against the same file from A1.2. `implement` adds to ARCH-5.1 that the contract file is the agent-facing subset. Why: the UI must stay free to change its own endpoints (chart, log), and `agents` must see every contract change in a diff. Rejected: freezing the whole generated schema — every UI change would bump the contract; `oasdiff` — a Go binary added to the image for one test.
- **D-7** Tiers and configs stay on `GET /api/v1/strategies`, which already serves them (AC-1); `GET /api/v1/strategy-types` keeps only the schemas. This replaces in part `B1-strategy-sdk` D-7 ("`B4-api` adds tiers and configs to the same resource"). Why: `B2-run-viewer` built tiers and configs on `/strategies`, and the UI and `agents` read both lists anyway. Rejected: moving them into `strategy-types` — the same data in two resources, or a UI change for nothing.
- **D-8** Comparison is a minimal B4 item (B4.18), taken from B5.5: summaries side by side and the config values that differ (founder, 2026-12-13). Why: the assistant must answer "which is better and why" from results now (BTS-1.1); equity overlays and trade-by-trade matching wait for B5. Rejected: the assistant fetching each summary and diffing configs itself — the model would compute the differences, against ARCH-7.3.

## 11. Open questions

_None._
