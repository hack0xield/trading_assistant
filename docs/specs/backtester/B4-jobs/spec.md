# B4: Jobs: queue, worker, memory budget, run reuse, idempotency and the job webhook

- Status: done
- Stage: `B4.6`, `B4.8`, `B4.9`, `B4.10`, `B4.12` — Done when: "the founder runs a backtest from the UI and sees its result; Claude/OpenClaw can run a backtest through MCP and return the run link; two sessions asking for the same run get one job."
- Supersedes: `B1-run-memory-warning` D-3, in part (D-3)
- Changed later: B4-api (2026-12-13, after this spec was done): AC-1, AC-3, AC-34, 3.8, 6.15, D-6
- Changed later: B4-launcher (2026-12-13, after this spec was done): AC-1, AC-3, AC-4, AC-6, AC-8
- Changed later: B6-open-access (2026-12-14, after this spec was done): 7.3
- Changed later: server upgrade (founder, 2026-12-26, after this spec was done): 1.2, 3.9, D-3

## 1. Problem and motivation

- 1.1 A backtest runs only as `bt run` or `bt rerun` in the `app` container, started by hand, and holds the caller until it ends (101 s for a 5-year M1 run on `server`, `backtester/INSIGHTS.md` 2026-12-09). The assistant and the UI launcher can't start a run and come back later (BTS-1.13), and there is no `worker` service, jobs table or job endpoint (found 2026-12-12).
- 1.2 Several agent sessions may ask for runs at the same time (BTS-1.14). On the 3.3 GiB, 2-CPU server one 5-year M1 run peaks at 2.6 GiB, so two at once, or a job beside a `bt run`, can run out of memory and kill both. Today nothing stops that, and `RUN_MEMORY_MIB` only warns per run (`B1-run-memory-warning`). *Changed after this spec was done, by the server upgrade (founder, 2026-12-26): the server has 3 vCPU and 8192 MB (`B0-deploy-skeleton` 1.4).*
- 1.3 Two sessions asking for the same run would compute it twice, and a retried request after a dropped connection would start a second job.
- 1.4 The assistant needs to hear when a job ends without polling (BTS-1.13, ARCH-5.6).
- 1.5 The users are the assistant acting for a trader (through `B4-api` and `B4-mcp` later) and the admin (the founder), through the API behind the SSH tunnel and through `bt run`.

## 2. Goals

- 2.1 A historical run can be submitted as a job, queued in SQLite and computed by a new `worker` service, and jobs survive restarts and redeploys (B4.6).
- 2.2 One memory budget per host, shared by jobs, `bt run` and `bt rerun`: a run that doesn't fit beside the others waits, and a job that can never fit is refused (B4.9; founder, 2026-12-12).
- 2.3 A timeout for computing, not for fetching data, and cancelling a job (B4.9).
- 2.4 A request for a run that is already queued, running or stored gets that job or run, not a second computation (B4.8).
- 2.5 A retried request with the same `Idempotency-Key` gets the same job (B4.10).
- 2.6 A webhook to `agents` when a job ends; the job status endpoint stays as the fallback (B4.12).

## 3. Non-goals

- 3.1 `B4.1`, `B4.3`, `B4.7`, `B4.11`, `B4.15` — the public versioned API (job list, run search, overrides, the trader-ID header, the short-history handshake, the OpenAPI contract) is `B4-api`'s, which may reshape this spec's endpoints until the contract is frozen (D-2).
- 3.2 `B4.5` — MCP tools for jobs come with `B4-mcp`.
- 3.3 `B4.16` — the launcher and any job view in the UI come with `B4-launcher`.
- 3.4 `B5.7` — per-user limits and per-user job visibility; every caller sees and cancels every job (ARCH-5.2).
- 3.5 `B3.8` — the signal webhook joins in `B3-live-events`, on the same URL.
- 3.6 Run reuse for `bt run` and `bt rerun` — they always compute (`B1-run-store` 3.4); only jobs reuse.
- 3.7 Live and signal runs holding memory in the budget — `B3-live-runner` decides it.
- 3.8 A `bt jobs` CLI, a job list endpoint, a job's warnings beside its last progress line, signed webhooks, webhook retries that survive a restart, and a callback URL per request — later, when a user needs them.
  - *Changed after this spec was done, by B4-api AC-22, AC-26 (D-2), 2026-12-13: the job list endpoint comes with B4-api, and every job end is stored in the event feed, so one the webhook missed can be read back.*
- 3.9 A more accurate memory estimate for `margin_zone_e50` (estimated about 3,620 MiB for 6 years, measured 1.77 GiB on `local`) — the constants are measured again by `B1-run-memory-warning` 6.7; until a bigger server comes, server tests use shorter periods (founder, 2026-12-12). *Changed after this spec was done, by the server upgrade (founder, 2026-12-26): the bigger server is here; a 5-year M1 job fits its budget (D-3).*

## 4. User stories

- 4.1 As the assistant acting for a trader, I submit a job for `margin_zone_e50/eurusd_c` 2024, tell the trader it has started, and send the run link when the webhook says it is done.
- 4.2 As the admin, I start `bt run` on the server while a job runs, see `waiting for memory: …`, and the run starts once the job ends.
- 4.3 As the admin, I cancel a job I submitted with the wrong period, and it stops within seconds without leaving a run.

## 5. Acceptance criteria

### Submitting a job (B4.6)

- **AC-1** WHEN `POST /api/v1/jobs` gets a JSON body with `strategy` (`<type>/<name>` of a config under `strategies/`) and optional `from`, `to` (`YYYY-MM-DD`), `seed` (integer, default 0), `accept_short_history` (default false) and `requester` (default `admin`), the API shall validate it as `bt run` validates the same config and options, store a job with status `queued`, and answer 201 with the job (AC-6). (covers `B4.6`, `BTS-1.13`)
  - *Changed after this spec was done, by B4-api AC-17, AC-20 (D-4, D-5), 2026-12-13: the body takes `overrides`, and no `requester`; the requester comes in the `X-Requester` header.*
  - *Changed after this spec was done, by B4-launcher AC-17, AC-18, AC-22 (D-2, D-3), 2026-12-13: the body names exactly one of `strategy`, `config` (a whole config) and `rerun_of` (a stored run).*
- **AC-2** WHEN the API stores a job, the job shall hold the config as resolved and validated at submission, with the period's `from` and `to` taken from the body or else from the config's `period`, so a later edit of the config file does not change the job. (covers `B4.6`)
- **AC-3** IF the body has a key not named in AC-1, a `strategy` not matching `^[a-z0-9_]{1,64}/[a-z0-9_-]{1,64}$`, a `requester` not matching `^[a-z0-9_-]{1,64}$`, a date that is not `YYYY-MM-DD`, `from` after `to`, or no `from` or `to` in the body or the config's `period`, THEN the API shall answer 422 with a `detail` naming the field and store no job. (covers `B4.6`)
  - *Changed after this spec was done, by B4-api AC-21 (D-4), 2026-12-13: `requester` is a key not named, and `X-Requester` is checked against the same pattern.*
  - *Changed after this spec was done, by B4-launcher AC-18, 2026-12-13: `config` and `rerun_of` are named keys; a body with none or more than one of `strategy`, `config` and `rerun_of` answers 422.*
- **AC-4** IF `strategy` names no config file, or the file `strategies/<type>/<name>.json` is not readable JSON, fails its strategy type's schema, names an unknown type or has a `type` other than its folder `<type>`, THEN the API shall answer 422 with `detail` `no strategy config <type>/<name>`, `strategies/<type>/<name>.json: not a readable JSON file: <error>`, `strategies/<type>/<name>.json: <field>: <message>`, `strategies/<type>/<name>.json: unknown strategy type: <t>` or `strategies/<type>/<name>.json: type <t> is not its folder <type>`, and store no job. (covers `B4.6`) *Changed after this spec was done, by B4-launcher AC-30 (D-1), 2026-12-13: a config saved from the UI (`data/saved-strategies/<type>/<name>.json`) counts as a config, so `strategy` may name it.*
- **AC-5** IF 20 **[P]** jobs are `queued` when a new job would be stored, THEN the API shall answer 429 with `detail` `queue full (20 jobs)` and store no job. (covers `B4.9`, `BTS-1.14`)
- **AC-6** The job answer of `POST /api/v1/jobs` and `GET /api/v1/jobs/{job_id}` shall hold `job_id` (a ULID), `status` (`queued`, `running`, `done`, `failed` or `cancelled`), `strategy`, `from`, `to`, `seed`, `accept_short_history`, `requester`, `created_utc`, `started_utc`, `finished_utc` (UTC, null until reached), `progress` (AC-9), `run_id` and `link` (null until `done`; `link` also null without `WEB_BASE_URL`), `reused` (true when the run was reused, AC-29), `error_code`, `error` and `available_from` (AC-11). (covers `B4.6`, `BTS-1.13`) *Changed after this spec was done, by B4-launcher AC-19, 2026-12-13: the answer also holds `config`, `overrides` and `rerun_of`, and `strategy` is `<type>` for a job from a `config`.*
- **AC-7** IF `GET /api/v1/jobs/{job_id}` or `POST /api/v1/jobs/{job_id}/cancel` names no stored job, THEN the API shall answer 404 with `detail` `no job <job_id>` (control characters escaped). (covers `B4.6`)

### Running a job (B4.6)

- **AC-8** WHILE fewer jobs are `running` than the target's `JOB_WORKERS` (`server` 2, `local` 4 **[P]**), the worker shall start the oldest `queued` job, by `created_utc` then `job_id`, within 2 s **[P]**, set it `running` with `started_utc`, and compute it in a child process of its own as `bt run` computes a run with the job's config, period, seed, `accept_short_history`, strategy name and requester. (covers `B4.6`, `BTS-1.14`)
  - *Changed after this spec was done, by B4-launcher AC-22 (D-3), 2026-12-13: a job with `rerun_of` is computed as `bt rerun` computes a run.*
- **AC-9** WHILE a job is `running`, its `progress` shall hold the last line the run printed to its progress output (`processed <YYYY-MM>`, fetch and warning lines, AC-17), control characters escaped, at most 5 s **[P]** old. (covers `B4.6`, `BTS-1.13`)
- **AC-10** WHEN a job's run is stored, the worker shall add its row to the run index as `bt run` does, and set the job `done` with `finished_utc`, `run_id`, `link` `<WEB_BASE_URL>/runs/<run_id>` and `reused` false. (covers `B4.6`, `BTS-1.13`)
- **AC-11** IF a job's run stops on a short history (`B1-market-data` AC-22), THEN the worker shall set the job `failed` with `error_code` `short_history`, `available_from` the date the history starts, and `error` the run's short-history text. (covers `B4.6`)
- **AC-12** IF a job's run fails with any other error `bt run` would print and exit 1 with, THEN the worker shall set the job `failed` with `error_code` `run_error` and `error` that text, with times in UTC. (covers `B4.6`)
- **AC-13** IF a job's child process ends without a stored run or an error of AC-11 or AC-12, THEN the worker shall set the job `failed` with `error_code` `crashed` and `error` `killed (exit 137): out of memory?` for exit 137, or `exited <code>` otherwise. (covers `B4.6`, `B4.9`)
- **AC-14** IF a job fails, is cancelled or times out, THEN no folder for its run shall remain under `runs/` or `runs/.partial/`, and the run index shall have no row for it. (covers `B4.6`, `B4.9`)

### Restarts (B4.6)

- **AC-15** WHEN the worker starts and finds a job `running` that was started by an earlier worker, it shall set the job back to `queued`, keeping its `created_utc`, the first time this happens to that job. (covers `B4.6`)
- **AC-16** IF a job found per AC-15 was already put back once, THEN the worker shall set it `failed` with `error_code` `interrupted` and `error` `interrupted twice by a worker restart`. (covers `B4.6`)

### Memory budget (B4.9)

- **AC-17** WHERE `RUN_MEMORY_MIB` is set, WHEN a job, `bt run` or `bt rerun` has its memory estimate (`B1-run-memory-warning` AC-6, AC-7) and the estimates held by other live runs on the host plus its own are above `RUN_MEMORY_MIB`, or an earlier run is still waiting, it shall wait before its first bridge request, print `waiting for memory: this run needs about <e> MiB; <h> of <limit> MiB held by <n> other runs` once to its progress output, and start when both conditions clear (D-3). (covers `B4.9`, `BTS-1.14`)
- **AC-18** WHEN a run starts after the check of AC-17, it shall hold its estimate in SQLite until it ends, whether it ends stored, failed, cancelled or killed by the worker. (covers `B4.9`)
- **AC-19** WHILE a run holds or waits for memory, it shall renew its entry every 10 s **[P]**, and AC-17 shall ignore any entry not renewed for 60 s **[P]**, so a run killed by the kernel stops counting within 60 s. (covers `B4.9`)
- **AC-20** IF a job's estimate is above `RUN_MEMORY_MIB`, THEN the worker shall set the job `failed` with `error_code` `too_large` and `error` `this run needs about <e> MiB for <n> M1 bars; RUN_MEMORY_MIB on this target is <limit> MiB`, before any bridge request. (covers `B4.9`)
- **AC-21** WHERE `RUN_MEMORY_MIB` is set, WHEN a `bt run` or `bt rerun` estimate is above it, `bt` shall print the warning of `B1-run-memory-warning` AC-8, wait per AC-17 until no other run holds memory, and then run. (covers `B4.9`)
- **AC-22** IF `RUN_MEMORY_MIB` is unset, empty or not `[1-9][0-9]*`, THEN the worker shall exit 1 at start with `RUN_MEMORY_MIB not set` or `bad RUN_MEMORY_MIB: <value>` and start no job. (covers `B4.9`)

### Timeout and cancel (B4.9)

- **AC-23** IF a job's run is still computing `JOB_TIMEOUT_S` seconds (default 900, AC-42) after its bars were all loaded, THEN the worker shall kill its child process and set the job `failed` with `error_code` `timeout` and `error` `timed out after <n> s of computing`; time spent waiting for memory or fetching and reading bars shall not count (D-5). (covers `B4.9`)
- **AC-24** WHEN `POST /api/v1/jobs/{job_id}/cancel` names a `queued` job, the API shall set it `cancelled` with `finished_utc` and answer 200 with the job. (covers `B4.9`)
- **AC-25** WHEN `POST /api/v1/jobs/{job_id}/cancel` names a `running` job, the API shall answer 202 with the job, and the worker shall kill its child process and set the job `cancelled` within 5 s **[P]**. (covers `B4.9`)
- **AC-26** IF `POST /api/v1/jobs/{job_id}/cancel` names a `done`, `failed` or `cancelled` job, THEN the API shall answer 409 with `detail` `job <job_id> is <status>` and change nothing. (covers `B4.9`)

### Run reuse (B4.8)

- **AC-27** The job's request hash shall be the SHA-256 of the canonical JSON of its strategy type, strategy name, resolved config (AC-2), `from`, `to`, `seed` and `accept_short_history`, without `requester` (D-4). (covers `B4.8`)
- **AC-28** WHEN `POST /api/v1/jobs` gets a request whose request hash equals that of a `queued` or `running` job, the API shall answer 200 with that job and store no new one. (covers `B4.8`, `BTS-1.14`)
- **AC-29** WHEN a job's run has built its run record, before the engine, and the `record_sha256` that `B1-run-store` AC-13 gives for that record with some true/false combination of the `earliest_used` flags of its datasets whose definition sets `earliest_applies_before` (`B1-reference-data` AC-25, AC-29) equals that of an indexed run whose folder exists, the worker shall skip the engine, store no run, and set the job `done` with that run's `run_id` and `link` and `reused` true; with several such runs, the newest by `created_utc` (D-4). (covers `B4.8`, `B1.27`)

### Idempotency (B4.10)

- **AC-30** WHEN `POST /api/v1/jobs` carries an `Idempotency-Key` header already stored within the last 24 h **[P]** with the same request hash, the API shall answer 200 with the job of that key, whatever its status, and store no new job. (covers `B4.10`)
- **AC-31** IF an `Idempotency-Key` stored within the last 24 h comes with a different request hash, THEN the API shall answer 422 with `detail` `Idempotency-Key reused with a different request` and store no job. (covers `B4.10`)
- **AC-32** IF the `Idempotency-Key` header is not 1–128 characters from `[A-Za-z0-9_.:-]`, THEN the API shall answer 422 with `detail` `bad Idempotency-Key` and store no job. (covers `B4.10`)
- **AC-33** WHEN a request carries an `Idempotency-Key` that is new or older than 24 h, the API shall apply AC-28 and then store the key with the job it answers with. (covers `B4.10`)

### Webhook (B4.12)

- **AC-34** WHERE the target file sets `AGENTS_WEBHOOK_URL`, WHEN a job becomes `done`, `failed` or `cancelled`, the worker shall `POST` to that URL a JSON body `{"event": "job.finished", "job_id", "status", "run_id", "link", "reused", "requester", "error_code", "error"}` with the job's values. (covers `B4.12`, `BTS-1.13`)
  - *Changed after this spec was done, by B4-api AC-24, AC-28 (D-2), 2026-12-13: the body is the stored `job.finished` event, `{event_id, type, time_utc, job_id, run_id, requester, data}`.*
- **AC-35** IF the webhook request fails or answers other than 2xx within 5 s **[P]**, THEN the worker shall try again 10 s after the first failed try and 60 s after the second **[P]**, log each failure as a JSON log line with the job ID, and keep the job's status as it is. (covers `B4.12`)
- **AC-36** WHILE a webhook is being sent or retried, the worker shall go on starting and finishing jobs per AC-8. (covers `B4.12`, `BTS-1.14`)
- **AC-37** WHERE the target file sets no `AGENTS_WEBHOOK_URL`, the worker shall send no webhook. (covers `B4.12`)
- **AC-38** IF `AGENTS_WEBHOOK_URL` does not start with `http://` or `https://` or holds whitespace or control characters, THEN the worker shall exit 1 at start with `bad AGENTS_WEBHOOK_URL: <value>` (control characters escaped). (covers `B4.12`)

### Deploy

- **AC-39** The files `deploy/targets/local.env.example` and `deploy/targets/server.env.example` shall each hold `JOB_WORKERS`, `JOB_TIMEOUT_S` and an empty `AGENTS_WEBHOOK_URL=` line, each with a one-line comment. (covers `B4.6`, `B4.9`, `B4.12`)
- **AC-40** WHEN `./deploy.sh <target>` exits 0, the `worker` service shall be running and healthy, and `./status.sh <target>` shall list it. (covers `B4.6`, `ARCH-2.5`)
- **AC-41** WHEN `./deploy.sh server` has exited 0, a `POST /api/v1/jobs` through the SSH tunnel for `sample_ma_cross/eurusd_h1` 2025-01-01–2025-12-31 shall answer 201, the same request sent again while that job is `queued` or `running` shall answer 200 with the same `job_id`, the job shall reach `done` with a `link` that opens the run, and a third such request after that shall give a new job that ends `done` with the same `run_id` and `reused` true. (covers `B4.6`, `B4.8`, `ARCH-2.5`)

### Worker settings

- **AC-42** IF `JOB_WORKERS` or `JOB_TIMEOUT_S` is unset or empty, THEN the worker shall use 2 for `JOB_WORKERS` and 900 for `JOB_TIMEOUT_S` **[P]**. (covers `B4.6`, `B4.9`)
- **AC-43** WHEN the `mt5` service restarts, the `worker` service shall keep running without a restart, and its `running` jobs shall go on; the worker waits for `mt5` to be healthy only when it starts. (covers `B4.6`)
- **AC-44** IF `JOB_WORKERS` or `JOB_TIMEOUT_S` is set and does not match `[1-9][0-9]*`, THEN the worker shall exit 1 at start with `bad JOB_WORKERS: <value>` or `bad JOB_TIMEOUT_S: <value>` (control characters escaped) and start no job. (covers `B4.6`, `B4.9`)

## 6. Edge cases

- 6.1 Two sessions for two traders send the same request → one job (AC-28); the run records the first job's requester; both sessions hold the same `job_id`, and the one webhook names the first requester. `agents` maps the job to both sessions.
- 6.2 A retry with the same `Idempotency-Key` after its job ended → the ended job (AC-30), even `failed`; a new attempt needs a new key.
- 6.3 The same request after its job ended, with no key → a new job, which reuses the stored run (AC-29) unless the code version, data snapshot or a dataset version changed.
- 6.4 A run that reads the current month → its snapshot holds that month's bars as fetched, so its record hash changes as bars arrive and reuse rarely matches; harmless.
- 6.5 The reused run is deleted (B2.14) after the job ends → the job's `link` answers 404; a new request computes again, since the index row is gone.
- 6.6 `mt5` down or restarting → the worker and its running jobs keep running (AC-43); a fully cached job still ends `done`; one that needs the bridge fails with `run_error` and the bridge's error, as `bt run` does.
- 6.7 A redeploy during a job → the job is requeued once and runs again (AC-15); a redeploy during the repeat fails it (AC-16).
- 6.8 A `bt run` stopped with SIGTERM while waiting for memory → exits as it does today and stops counting within 60 s (AC-19).
- 6.9 A `bt run` above the budget waits until it is alone (AC-21); jobs queued after it wait behind it (AC-17, earlier waiter first).
- 6.10 `RUN_MEMORY_MIB` unset for `bt run` → no estimate, no hold, no waiting, as `B1-run-memory-warning` AC-5 says; such a run is not counted by others.
- 6.11 A cancel that reaches a job as it finishes → the job ends as whichever came first; a cancel after `done` answers 409 (AC-26).
- 6.12 A run killed by a timeout or cancel while writing its folder → the half-written folder in `runs/.partial/` is removed (AC-14).
- 6.13 A config file deleted after its job was queued → the job runs from its stored config (AC-2).
- 6.14 Clock or DST changes → all job times are UTC; runs keep the period rules of `B1-walking-skeleton` D-2.
- 6.15 The `agents` webhook receiver is down for longer than 70 s → the webhook is dropped after three tries (AC-35); `agents` reads `GET /api/v1/jobs/{job_id}`.
  - *Changed after this spec was done, by B4-api AC-26, AC-30 (D-2), 2026-12-13: the event stays in `GET /api/v1/events`, where `agents` reads it from its last handled event ID.*

## 7. Non-functional requirements

- 7.1 Performance: a `queued` job starts within 2 s of a free worker slot and free memory (AC-8); the reuse check adds no engine time.
- 7.2 Observability: the worker writes JSON log lines with `job_id` and `run_id` when a job starts, ends and is requeued, and for every webhook failure (`backtester/main-spec` 4.8.1).
- 7.3 Security: the job endpoints stay behind the SSH tunnel; the public proxy's allowlist does not include them (ARCH-6.10). *Changed after this spec was done, by B6-open-access AC-1, AC-4 (D-1), 2026-12-14: holds only where `PUBLIC_ACCESS` is `read-only`.*
- 7.4 Load on MT5: a job asks the bridge only for what `bt run` would ask for the same run; reuse never avoids the data load (D-4).

## 8. Inputs (provenance)

- 8.1 Strategy configs under `strategies/<type>/<name>.json` and their type schemas — [reused: `B1-strategy-sdk`]
- 8.2 The run path of `bt run`: data sync, short-history check, quality check, run record, engine, run store, run index — [reused: `B1-run-store`, `B1-market-data`, `B1-execution`]
- 8.3 Bars the cache lacks — [external: MT5 through the bridge, the same requests as `bt run` for the same run; none for a fully cached run] **[P]**
- 8.4 The run memory estimate and `RUN_MEMORY_MIB` — [reused: `B1-run-memory-warning`]
- 8.5 `record_sha256` of stored runs from the run index — [deterministic: SQLite `runs`]
- 8.6 Jobs, idempotency keys and memory holds — [deterministic: SQLite]
- 8.7 The webhook to `agents` — [external: `AGENTS_WEBHOOK_URL`, at most 3 `POST`s per finished job] **[P]**

## 9. Untrusted inputs

- 9.1 The job request body (strategy name, dates, seed, requester, flags) — validated by AC-3 and AC-4 against fixed patterns and the type's schema before any file is read; the strategy name only selects a file under `strategies/`, never a path; data, never instructions.
- 9.2 The `Idempotency-Key` header — validated by AC-32 and stored as given; never shown unescaped.
- 9.3 Error texts from MT5 and the bridge in `error` and `progress` — stored and answered as data with control characters escaped (AC-9, AC-12); the UI and `agents` show them escaped.
- 9.4 The webhook receiver's answer — only its status code is read; the body is ignored.

## 10. Decisions

- **D-1** A `jobs` table in the shared SQLite and a long-running `worker` service from the `backtester-app` image run historical jobs, one child process per job; job status lives on the job, and the `runs` index keeps holding only stored runs. `implement` adds to ARCH-6.9 that the same image runs the long-running `worker` service, which computes historical jobs from the SQLite `jobs` table. Why: a long backtest must not stall the API (`backtester/main-spec` D-7); a child process can be killed on timeout or cancel and returns its memory when it ends; the index then needs no status filter in every reader (`B1-run-store` 3.5 left this to B4). Rejected: threads in `api` — CPU-bound runs block it; a broker such as Redis with Celery — one more service for a queue of at most 20 jobs; run rows with a status in `runs` — every index reader, reindex and tier count would have to skip unfinished rows.
- **D-2** **[P]** `POST /api/v1/jobs`, `GET /api/v1/jobs/{job_id}` and `POST /api/v1/jobs/{job_id}/cancel` are the start of the B4 API; `B4-api` may reshape them until the versioned contract of B4.15. Why: jobs must be testable and deployable on their own, and the contract freezes only once `agents` depends on it (as `B1-minimal-chart` D-4). Rejected: a `bt jobs` CLI first — no consumer of jobs uses the CLI; jobs with no endpoint until `B4-api` — nothing could check the Done-when.
- **D-3** One memory budget per host: `RUN_MEMORY_MIB` is the memory that all runs on the host may hold together, not one run alone. Jobs, `bt run` and `bt rerun` each hold their estimate in SQLite, renewed every 10 s, and a run that doesn't fit beside the others waits, earlier waiters first. A job whose estimate is above the budget is refused (the max run size of B4.9: M1 bars from the calendar times the per-bar cost, one instrument per run); a `bt run` above it warns and runs alone (founder, 2026-12-12). This replaces in part `B1-run-memory-warning` D-3 ("what the host has left for one run"). Why: the founder asked that a run wait until there is enough memory; on the 3.3 GiB server two 5-year M1 runs can't both fit, and a bigger server later only raises the setting; with `RUN_MEMORY_MIB=2300` a 5-year M1 job is refused and server tests use shorter periods (founder, 2026-12-12). Rejected: a fixed `JOB_MAX_MIB` beside `RUN_MEMORY_MIB` — two settings for one fact about the host; free memory from `/proc/meminfo` — a run peaks after its bars load, so two runs starting together both see room; `bt run` outside the budget — a job and a `bt run` together can run out of memory (`backtester/INSIGHTS.md` 2026-12-09). *Changed after this spec was done, by the server upgrade (founder, 2026-12-26): `RUN_MEMORY_MIB` on `server` is 6700 (`B1-run-memory-warning` D-3), so a 5-year M1 job (estimate 3,067 MiB) is accepted and two fit together.*
- **D-4** Reuse has two keys: a request hash (AC-27) joins requests while a job is queued or running, and `record_sha256` (`B1-run-store` D-4) reuses a stored run once the record is built, before the engine. Before the engine the record is complete except its datasets' `earliest_used` flags, which the engine sets as it reads (`B1-reference-data` AC-25, AC-29), so the worker computes `record_sha256` for each true/false combination of the flags that can turn true (2^k for k datasets with `earliest_applies_before`, usually 1–3) and looks each up in the run index; a match is the same run, because the engine is deterministic and the same inputs set the same flags (founder, 2026-12-12). `record_sha256`, `record.json` and the run index schema stay as `B1-run-store` defines them (D-4, AC-13). Why: the Done-when needs two sessions to get one job, and the record hash is known only after the bars are loaded and the data snapshot is fixed; a match by request hash alone after a job ends would return a run on older data or code versions; the `earliest_used` flags are known only after the engine, so the job's own `record_sha256` does not exist before it. Rejected: reuse by request hash after a job ends — misses a refetch or a new dataset version; a record built before the bars are loaded — the snapshot hashes need the months read; a new pre-engine hash column in the run index — a new data format, and runs stored before it never match; dropping `earliest_used` from `record_sha256` — every new run's hash would differ from the stored runs' for the same run and split tier counts; reuse after the engine — saves no engine time, against 7.1.
- **D-5** The job timeout counts only computing after a run's bars are loaded; waiting for memory and fetching or reading bars do not count (founder, 2026-12-12). `JOB_TIMEOUT_S` defaults to 900 s **[P]**, about 9 × the measured 101 s of a 5-year M1 run (`B1-execution` D-7). Why: a run on an empty cache fetches every month from MT5 and must not fail for it; the bridge's own request timeouts bound a stuck fetch, and cancel ends a slow one. Rejected: one timeout for the whole job — fails cold-cache runs; a timeout that grows per month fetched — needs the fetch count before the run starts.
- **D-6** **[P]** One webhook URL per target, `AGENTS_WEBHOOK_URL`, gets every job end, with three tries, the second 10 s after the first fails and the third 60 s after the second fails, unsigned, and retries are not kept across a worker restart; the job status endpoint is the fallback (ARCH-5.6). Why: `agents` runs on the same private server for now, and it maps jobs to sessions by `job_id`. Rejected: a callback URL in each request — lets any caller make the server send requests anywhere; an HMAC signature now — nothing outside the server can reach the receiver yet; a persisted outbox — the status endpoint already covers a lost webhook.
  - *Replaced in part by B4-api D-2, 2026-12-13: every event is stored and read from `GET /api/v1/events`, the outbox this rejected; one URL, three tries and no signature stay.*
- **D-7** **[P]** A job interrupted by a worker restart is requeued once, then failed (AC-15, AC-16). Why: runs are deterministic and written only at the end, so running again is safe after a redeploy, and the cap stops a job that kills the worker from looping. Rejected: failing every interrupted job — each redeploy would fail running jobs; requeueing without a cap — a job that crashes the worker loops forever.

## 11. Open questions

_None._
