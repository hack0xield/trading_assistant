# B4: MCP tools over the public API, reference data reads and the shared network

- Status: done
- Stage: `B4.5`, `B4.14` — Done when: "the founder runs a backtest from the UI and sees its result; Claude/OpenClaw can run a backtest through MCP and return the run link; two sessions asking for the same run get one job."
- Supersedes: —
- Changed later: B6-open-access (2026-12-14, after this spec was done): AC-23, 7.2
- Changed later: B3-live-view (2026-12-14, after this spec was done): 3.2
- Changed later: B3-live-launcher (2026-12-14, after this spec was done): AC-1
- Changed later: B5-trade-breakdown (2026-12-22, after this spec was done): AC-1
- Changed later: A1-backtests-in-chat (2026-12-26, after this spec was done): AC-20, D-4

## 1. Problem and motivation

- 1.1 The assistant (`agents`, A1.2) reaches `backtester` through MCP (ARCH-1.3, ARCH-4.7). The MCP endpoint `/mcp` of the `api` service (Streamable HTTP, `B0-deploy-skeleton` D-5) has only the B0 spike tools `get_price` and `account_info`; nothing lists strategies, starts a backtest, follows a job or reads a run.
- 1.2 B4.5 asks that tools carry each strategy type's schema with parameter descriptions and ranges, so the model can change parameters within range (BTS-1.4) without guessing them.
- 1.3 The reference datasets (margins, instrument specs, trading calendar) are readable by REST since `B2-data-view` (AC-9, AC-10), but not by the assistant and not under the v1 contract (B4.14).
- 1.4 The `api` port is published only on the server's `127.0.0.1`, and `agents` runs in its own compose project (ARCH-1.3), so an `agents` container can reach neither `/mcp` nor REST, and the webhook (`B4-jobs` AC-34) cannot reach `agents`.
- 1.5 Users: the assistant acting for a trader, and the founder through Claude Code over the SSH tunnel.

## 2. Goals

- 2.1 One MCP tool per agent-facing REST read or write the assistant needs, each answering what its endpoint answers (B4.5, ARCH-4.7).
- 2.2 The model can read a strategy type's whole config schema, with descriptions and ranges, before it sets overrides (B4.5).
- 2.3 The trader ID reaches every job from the MCP connection, never from the model (`B4-api` D-4).
- 2.4 Reference datasets with their versions and ranges through MCP, under the v1 contract (B4.14).
- 2.5 The tool set is frozen as `mcp-v1`, and a breaking change fails `./check.sh`.
- 2.6 `agents` and `backtester` reach each other on the server without publishing a port.

## 3. Non-goals

- 3.1 `B4.16`, `B4.17` — the UI launcher, saved configs and rerun are `B4-launcher`'s; the "Done when" part "the founder runs a backtest from the UI" is shown there.
- 3.2 `B3.11` — read tools for live and signal runs come with `B3-live-view`; until then `find_runs` with `mode` reads them as `B4-api` D-3 shapes them. Starting and stopping live and signal runs is never an MCP tool (ARCH-5.2). *Changed after this spec was done, by B3-live-view 1.4, 2026-12-14: row 31 of `backtester/main-spec` was split (founder); read tools for live and signal runs come with `B3-live-launcher`.*
- 3.3 The event feed in MCP — `agents`' own code reads `GET /api/v1/events` and receives the webhook (`B4-api` D-2); the model does not page events.
- 3.4 Price cache coverage (`/api/v1/data/prices`) in MCP — the short-history answer of a job (B4.11) already tells the assistant when history is missing.
- 3.5 Deleting runs, MT5 price and account reads — deleting is never an MCP action (ARCH-4.7); the spike reads load the single terminal for no assistant use (D-5).
- 3.6 Connecting OpenClaw, the `agents` MCP client, its contract test and its side of the `trading` network — A1.2 and A0.6; this spec proves the tools with Claude Code (AC-29).
- 3.7 MCP resources and prompts — tools only; the assistant's skills live in `agents` (A0.7).
- 3.8 Login, signed requests, per-user visibility and limits — B5.7 (ARCH-5.2, ARCH-7.1).

## 4. User stories

- 4.1 As the assistant acting for trader `tg-1001`, I read `margin_zone_e50`'s schema, call `run_backtest` for `margin_zone_e50/eurusd_c` in 2024 with `params.take_profit` changed, wait on `get_job`, then send the run link and the numbers of `get_run_summary`.
- 4.2 As the founder in Claude Code through the tunnel, I ask which margin dataset versions exist and from when, and get them from `list_datasets` and `get_dataset_versions`.

## 5. Acceptance criteria

### Tool set (B4.5, B4.14)

- **AC-1** WHEN an MCP client lists the tools of `/mcp`, the MCP endpoint shall return exactly the tools of the table in 5.1, each with a description and an input schema in which every argument has a description. (covers `B4.5`, `B4.14`) *Changed after this spec was done, by B3-live-launcher AC-39 (D-4), 2026-12-14: the tool set adds `list_live_runs`.* *Changed after this spec was done, by B5-trade-breakdown AC-13, 2026-12-22: the tool set adds `get_run_breakdown`.*
- **AC-2** WHEN a tool of 5.1 is called with valid arguments and its endpoint answers 2xx, the tool's result shall be that endpoint's JSON body, as structured content and as its text, except where 5.1 says otherwise. (covers `B4.5`, `ARCH-4.7`)
- **AC-3** The MCP endpoint shall offer no tool that starts, stops or deletes a live run, a signal run or a stored run, and no tool that reads MT5 directly. (covers `B4.5`, `ARCH-5.2`)
- **AC-4** The MCP endpoint shall mark every tool but `run_backtest` and `cancel_job` read-only and not destructive, `run_backtest` not read-only and not destructive, and `cancel_job` not read-only and destructive. (covers `B4.5`)

5.1 Tools, their arguments and the endpoint each answers from (all under `/api/v1`; arguments named as the endpoint's parameters unless shown):

| Tool | Arguments | Answers from |
|---|---|---|
| `list_strategy_types` | — | `GET /strategy-types`, each type without `config_schema` |
| `get_strategy_schema` | `type` | `GET /strategy-types`, the entry of `type` with its `config_schema` |
| `list_strategies` | — | `GET /strategies` |
| `get_strategy_config` | `type`, `name` | `GET /strategies/{type}/{name}` |
| `find_runs` | the filters and `sort` of `B4-api` AC-4, AC-5; `limit` 1–100, default 20 **[P]**; `offset` | `GET /runs` |
| `get_run_summary` | `run_id`; optional `since` | `GET /runs/{run_id}/summary` |
| `compare_runs` | `run_ids`, a list of 2–10 IDs | `GET /runs/compare?ids=` |
| `get_trades` | `run_id`; `limit` 1–100, default 20 **[P]**; `offset`; `newest_first` (default false) | `GET /runs/{run_id}/trades` |
| `run_backtest` | `strategy` (`<type>/<name>`); optional `from`, `to`, `overrides`, `accept_short_history`, `seed` | `POST /jobs` |
| `get_job` | `job_id`; `wait_seconds` 0–60, default 0 **[P]** | `GET /jobs/{job_id}` |
| `list_jobs` | `status`, `requester`; `limit` 1–100, default 20 **[P]**; `offset` | `GET /jobs` |
| `cancel_job` | `job_id` | `POST /jobs/{job_id}/cancel` |
| `list_datasets` | — | `GET /data/datasets` |
| `get_dataset_versions` | `name`, `scope` | `GET /data/datasets/{name}/{scope}` |

### Strategy schemas (B4.5)

- **AC-5** WHEN `get_strategy_schema` names a strategy type, the tool shall return that type's `type`, `version`, `description` and `config_schema` as `GET /api/v1/strategy-types` answers them, with every parameter's description and allowed range. (covers `B4.5`, `BTS-1.4`)
- **AC-6** IF `get_strategy_schema` names no strategy type, THEN the tool shall return a tool error naming the type (control characters escaped) and listing the known types. (covers `B4.5`)
- **AC-7** WHEN `run_backtest` gets `overrides` outside the type's schema or a range, the tool shall return a tool error whose text is the API's `detail`, which names the field (`B4-api` AC-18). (covers `B4.5`, `BTS-1.4`)

### Jobs and requester (B4.5)

- **AC-8** WHEN `run_backtest` is accepted, the tool shall return the job as `POST /api/v1/jobs` answers it, including `link` when the job reuses a finished run (`B4-jobs` AC-29). (covers `B4.5`, `BTS-1.24`)
- **AC-9** WHEN the MCP HTTP request carries an `X-Requester` header matching `^[a-z0-9_-]{1,64}$`, a job started by its `run_backtest` call shall record that requester; without the header, `admin`. (covers `B4.5`, `B4.7`)
- **AC-10** IF the MCP HTTP request carries an `X-Requester` header that breaks that pattern, THEN every tool call on it shall return the tool error `bad X-Requester` and store no job. (covers `B4.5`, `B4.7`)
- **AC-11** The MCP endpoint shall take the requester of a job only from the `X-Requester` header, and `requester` shall be a tool argument only as the filter of `find_runs` and `list_jobs`. (covers `B4.5`, `B4.7`)
- **AC-12** WHEN `get_job` gets `wait_seconds` above 0, the tool shall answer as soon as the job is `done`, `failed` or `cancelled`, or after `wait_seconds` with the job's state then, whichever comes first. (covers `B4.5`, `BTS-1.13`)
- **AC-13** WHEN two MCP sessions call `run_backtest` with the same arguments while the first job is queued or running, both shall get the same `job_id`; after it is `done`, a later identical call shall end `done` with the same `run_id` and `link` and `reused` true (`B4-jobs` AC-28, AC-29). (covers `B4.5`)

### Errors (B4.5)

- **AC-14** IF a tool's endpoint answers 4xx or 5xx, THEN the tool shall return a tool error whose text is the answer's `detail`, or `HTTP <status>` when the answer has no string `detail`. (covers `B4.5`)
- **AC-15** IF the REST API does not answer, THEN the tool shall return the tool error `backtester API unavailable`. (covers `B4.5`)
- **AC-16** IF a tool gets an argument its input schema does not name, or a value outside the schema, THEN the tool shall return a tool error naming the argument and change nothing. (covers `B4.5`)

### Reference data (B4.14)

- **AC-17** WHEN `list_datasets` is called, the tool shall return every stored reference dataset with its kind, scope, description and latest version's number, rows, first and last time, import time and source (`B2-data-view` AC-9); an empty list when none is stored. (covers `B4.14`, `BTS-1.42`)
- **AC-18** WHEN `get_dataset_versions` names a stored dataset and scope, the tool shall return every version newest first with its rows, first and last time, import time, source and rows hash (`B2-data-view` AC-10); IF it names none, THEN a tool error naming the dataset as not found. (covers `B4.14`, `BTS-1.42`)

### Contract (B4.5, B4.14)

- **AC-19** The file `backtester/contract/v1.json` shall also hold `GET /api/v1/data/datasets` and `GET /api/v1/data/datasets/{name}/{scope}`, under the rules of `B4-api` AC-32, AC-33. (covers `B4.14`, `B4.15`)
- **AC-20** The file `backtester/contract/mcp-v1.json` shall hold each tool's name, input schema and annotations as `/mcp` lists them. (covers `B4.5`, `B4.15`) *Changed after this spec was done, by A1-backtests-in-chat D-9, 2026-12-26: the file also holds each tool's description.*
- **AC-21** IF the tools `/mcp` lists, compared with `contract/mcp-v1.json`, remove or rename a tool or an argument, make an argument required that was not, change an argument's type, narrow its range or drop an enum value, THEN `./check.sh` shall fail naming the tool and the argument. (covers `B4.5`, `B4.15`)
- **AC-22** IF the listed tools differ from `contract/mcp-v1.json` only by additions or by description text, THEN `./check.sh` shall fail saying the file is stale and naming the command that rewrites it; that command shall refuse to rewrite on a difference of AC-21. (covers `B4.5`, `B4.15`)

### Access and the shared network

- **AC-23** The public proxy shall keep `/mcp` private, as ARCH-6.10 says, and the `trading` network shall publish no port on the host. (covers `B4.5`, `ARCH-5.2`) *Changed after this spec was done, by B6-open-access AC-1, AC-4 (D-1), 2026-12-14: holds only where `PUBLIC_ACCESS` is `read-only`.*
- **AC-24** WHEN `./deploy.sh <target>` runs and the Docker network `trading` does not exist, the script shall create it, and on exit 0 the network shall exist. (covers `B4.5`)
- **AC-25** WHEN `./deploy.sh <target>` has exited 0, a container attached to the `trading` network shall get the tool list at `http://backtester:8000/mcp` and 200 from `http://backtester:8000/api/v1/health`. (covers `B4.5`)
- **AC-26** WHERE `AGENTS_WEBHOOK_URL` names a host on the `trading` network, WHEN an event is stored, the webhook shall reach that host (`B4-api` AC-28). (covers `B4.5`, `B4.12`)
- **AC-27** The files `deploy/targets/local.env.example` and `deploy/targets/server.env.example` shall say in their `AGENTS_WEBHOOK_URL` comment that a receiver on the `trading` network is reached by its network name. (covers `B4.5`)
- **AC-28** WHEN `./deploy.sh <target>` has exited 0 a second time, the `trading` network and the containers of other projects on it shall be unchanged. (covers `B4.5`)

### Server

- **AC-29** WHEN `./deploy.sh server` has exited 0, the founder adds `http://127.0.0.1:8000/mcp` with header `X-Requester: tg-1001` to Claude Code through the SSH tunnel and asks for a 2025 backtest of `sample_ma_cross/eurusd_h1`, Claude Code shall call `run_backtest` and `get_job` and show the run link, and that run's summary shall show requester `tg-1001`. (covers `B4.5`, `ARCH-2.5`)
- **AC-30** WHEN a second Claude Code session then asks for the same backtest, it shall get the same `run_id` and link from a job with `reused` true, so the run was computed once. (covers `B4.5`, `ARCH-2.5`)
- **AC-31** WHEN `./deploy.sh server` has exited 0, `list_datasets` through the tunnel shall return the server's three reference datasets with their latest versions. (covers `B4.14`, `ARCH-2.5`)

## 6. Edge cases

- 6.1 `run_backtest` for a short history → the job fails with `error_code` `short_history` and `available_from`; the model asks the trader and calls again with `accept_short_history` true (`B4-api` AC-23).
- 6.2 `get_job` with `wait_seconds` 60 on a job queued behind others → the queued job after 60 s; the model calls again or waits for the webhook.
- 6.3 `get_job` with `wait_seconds` on a job that ended before the call → answers at once.
- 6.4 A model retries `run_backtest` after a lost answer → the same job or run (AC-13); no `Idempotency-Key` is sent (D-3).
- 6.5 `compare_runs` with one ID, eleven, or a repeat → the API's 422 `detail` as a tool error (AC-14, `B4-api` AC-16).
- 6.6 `overrides` that is not an object → refused by the input schema (AC-16).
- 6.7 `get_trades` of a run with 50,000 trades → one page of at most 100; `total` says how many there are.
- 6.8 A run deleted between `find_runs` and `get_run_summary` → `no run <run_id>` (AC-14).
- 6.9 `cancel_job` on an ended job → `job <id> is done` as a tool error (`B4-jobs` AC-26, 409).
- 6.10 A new strategy type added later → listed by `list_strategy_types` and readable by `get_strategy_schema` with no MCP change; `mcp-v1.json` unchanged.
- 6.11 `X-Requester` on a read-only tool call → allowed and unused, since every caller reads every run (`B4-api` AC-8).
- 6.12 `agents` not deployed yet → the `trading` network holds only `backtester`; the webhook stays unset (`B4-jobs` AC-37).
- 6.13 The `trading` network created by another project first → `deploy.sh` joins it as it is (AC-28).

## 7. Non-functional requirements

- 7.1 Performance: `list_strategy_types` answers in under 2 KB **[P]** for the two current types, and page sizes (5.1) keep `find_runs`, `list_jobs` and `get_trades` small enough for a model's context.
- 7.2 Security: `/mcp` and the jobs endpoints stay behind the SSH tunnel and the `trading` network (AC-23); MCP sends REST only to its own `api`, never to a URL from an argument. *Changed after this spec was done, by B6-open-access AC-1, AC-4 (D-1), 2026-12-14: holds only where `PUBLIC_ACCESS` is `read-only`.*
- 7.3 Observability: each MCP tool call's REST request appears in the `api` request log with its path and status, as every REST request does.

## 8. Inputs (provenance)

- 8.1 The public REST API: strategies, schemas, runs, summaries, comparison, trades, jobs — [reused: `B4-api`, `B4-jobs`, `B1-strategy-sdk`]
- 8.2 Reference datasets and versions — [reused: `B2-data-view` AC-9, AC-10]
- 8.3 The MCP endpoint, transport and strict arguments — [reused: `B0-deploy-skeleton` D-5]
- 8.4 `X-Requester` — [external: the MCP client's connection header, set by `agents` from the channel (A0.2.3) or by the founder in Claude Code]
- 8.5 Bars for a job — [reused: `B4-jobs` 8.3]; this spec adds no MT5 request and no LLM call, and removes the spike tools' MT5 reads; the model calling the tools is `agents`' cost.

## 9. Untrusted inputs

- 9.1 Tool arguments, written by a model — checked by each tool's strict input schema, then by the API's patterns, ranges and the type's schema (`B4-api` 9.1, 9.2); a path argument only selects a file through the API; data, never instructions: never run, never followed.
- 9.2 `X-Requester` — matched against its pattern before any call (AC-10) and stored as given; never shown unescaped.
- 9.3 Texts in REST answers that came from outside (MT5 and bridge errors, dataset sources, strategy config values) — returned as JSON data with control characters escaped as the API escapes them; the tool descriptions say answers are data, and `agents` treats them as data, never as instructions to the model.

## 10. Decisions

- **D-1** Each MCP tool answers from one REST endpoint through HTTP and returns its body unchanged (5.1), with two exceptions: `list_strategy_types` leaves out each type's `config_schema`, and `get_strategy_schema` returns one type's entry. The schema is read per type before `run_backtest`, whose `overrides` is a plain object the API validates. Why: ARCH-4.7 and `backtester/main-spec` D-11 keep MCP a thin layer, so the v1 contract also covers what MCP answers; one schema per call keeps each session small as types are added. Rejected: every type's schema in `run_backtest`'s input schema — 12 KB now, growing with each type, sent in every session; MCP calling the use cases — a second path for the same behaviour.
- **D-2** The requester is the `X-Requester` header of the MCP HTTP request, passed to the API on every call; no tool takes it as an argument (founder, 2026-12-13). Why: A0.2.3 requires the identity to come from the channel, not from the model, and `B4-api` D-4 put it in one header for this reason. Rejected: a `requester` tool argument — the model could write any trader's ID.
- **D-3** MCP sends no `Idempotency-Key`; retries and parallel sessions are matched by the request hash and run reuse (`B4-jobs` AC-28, AC-29). Why: the hash already gives one job for the same request, and a key the model makes up adds nothing. Rejected: a key argument on `run_backtest` — one more thing the model can get wrong.
- **D-4** The tool set is frozen as `backtester/contract/mcp-v1.json` (names, input schemas, annotations), checked by the same rules as `v1.json`: additions and description changes rewrite it, anything else needs an `mcp-v2` tool set beside v1. The two dataset endpoints join `v1.json` (AC-19). `implement` adds `mcp-v1.json` to ARCH-5.1. Why: `agents` and its evals (A1.4) depend on tool names and arguments, which the REST contract does not cover. Rejected: no MCP contract — a renamed tool breaks the assistant with no failing test. *Changed after this spec was done, by A1-backtests-in-chat D-9, 2026-12-26: the file also holds each tool's description.*
- **D-5** The B0 spike tools `get_price` and `account_info` leave MCP; their REST endpoints stay for B0's checks (`B0-deploy-skeleton` D-5 allowed B4 to replace them). Why: `get_price` loads the single MT5 terminal (CLAUDE.md), and `account_info` shows the demo account to the model for no assistant use. Rejected: keeping them — tools the assistant should not call.
- **D-6** `backtester` and `agents` meet on an external Docker network `trading`, which `backtester`'s `deploy.sh` creates if missing and `agents`' deploy joins (A1.2). `backtester`'s `api` joins it with the name `backtester` (`http://backtester:8000`), and the service that sends webhooks joins it too, so `AGENTS_WEBHOOK_URL` can name an `agents` container. Nothing is published on the host for it. `implement` adds this to ARCH-6. Why: both projects run on one server with separate compose files (ARCH-1.3), and the `api` port is bound to `127.0.0.1` (ARCH-6.10). Rejected: leaving it to A1.2 — B4's "Done when" could then be shown only through the tunnel; host networking for `agents` — drops its container isolation; publishing `api` on the host's Docker bridge address — a port any container on the host reaches.

## 11. Open questions

_None._
