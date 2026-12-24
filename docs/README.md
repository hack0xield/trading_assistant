# Docs

This repo's overlay of the sdd conventions: the `sdd` plugin's [`docs/conventions.md`](https://github.com/hack0xield/claude-sdd-marketplace/blob/main/plugins/sdd/docs/conventions.md), cited as `conventions <n.n>`. The rules are there; this page holds only the doc layout and the project slots of conventions 1.3, and never changes a rule. The **owner** there is the founder here (`owner_term` in `.claude/sdd.json`).

Sections 2–8 of this file moved to the plugin's `conventions.md` with the same numbers (2026-12-22). Older docs that cite `docs/README.md <n.n>` for one of them mean `conventions <n.n>`.

## 1. Layout

`docs/` is the architectural specification: what the product does and its overall structure. A feature gets a permanent spec (what and why) and a temporary plan (how), both under `specs/`.

| Path | Holds | IDs |
|---|---|---|
| `product.md` | What the assistant does and for whom | `BIZ` |
| `product-backtester.md` | What `backtester` does and for whom | `BTS` |
| `glossary.md` | Product and domain terms | — |
| `architecture.md` | Overall structure: projects and module boundaries, contracts, data flow, tech stack, deploy, invariants. Diagrams in Mermaid | `ARCH` |
| `roadmap.md` | Order of work and stage status | `DEV` |
| `roadmap-backtester.md`, `roadmap-assistant.md` | Stages, their items and "Done when" | `B0.1`, `A0.1` |
| `specs/<project>/main-spec.md` | How one project (`backtester`, `assistant`) is built: concepts, module map, decisions and the building blocks that become its feature specs. Permanent | `D-1` |
| `specs/<project>/<stage-id>-<slug>/spec.md` | Feature spec for one stage item or a tight group (conventions §7). Permanent | `AC-1`, `D-1` |
| `specs/<project>/<stage-id>-<slug>/plan.md` | Implementation plan for that spec (conventions §8). Temporary: deleted when the spec is `done` | — |
| `specs/agent-workflow/<slug>/` | One piece of repo tooling work (conventions 6.4): a temporary `plan.md`, and a permanent `spec.md` when the founder asks for one | `AC-1`, `D-1` |
| `strategies/<type>/` | The founder's strategy descriptions, one folder per strategy type: `README.md` and the verbatim `source/` files (read-only). Conventions: [strategies/README.md](strategies/README.md) | — |
| `specs/<project>/bugs/bugs_<YYYY-MM-DD>.md` | Bugs found in use in one project on one day, not yet fixed, until each moves to a B6 item or a spec fix | — |
| `guides/<slug>.md` | How-to guides, one task each. Result doc (conventions 3.5) | — |
| `../<project>/README.md` | Project overview, API, env vars, ops and runbook commands. Result doc (conventions 3.5). API reference is generated from the OpenAPI schema (B4.15), not hand-written | — |
| `original_context/promt.txt` | The founder's original brief, in Russian. Read-only | — |
| `../INSIGHTS.md`, `../<project>/INSIGHTS.md` | Engineering findings (conventions 3.6) | — |

## 9. Project specifics

Each item fills one slot of conventions 1.3.

- **9.1** IDs and extra docs (slot 1). Prefixes: `BIZ` (`product.md`), `BTS` (`product-backtester.md`), `ARCH`, `DEV` (`roadmap.md`, whose §7 is the stage status table). Stage items are `B<n>.<m>` (`roadmap-backtester.md`) and `A<n>.<m>` (`roadmap-assistant.md`); the spikes are B0 and A0 (conventions 5.6, 6.2). IDs are stable from 2026-11-28. The extra doc kinds are the strategy descriptions, the bug lists and the founder's brief (the table above). A fix spec for bugs found in use is a folder directly under its project, `specs/<project>/<slug>-<date>/` (`backtester/main-spec` 8.8).
- **9.2** Contract (slot 2, conventions 7.12).
  - Contract: the `assistant` project and MCP clients; the versioned REST API from B4.15 on (before it, only an endpoint a spec's decision names as contract); CLI commands, options, exit codes and any output a script or the founder's procedure parses; files and config formats that people write or that outlast a code version (strategy configs, `runs/<run_id>/`, the Parquet cache layout, `.env.example` variables); what the trader or admin sees and does, at the level of what they see, not how it is drawn.
  - Not contract: process and thread model, module placement, function and class names; SQLite tables and columns no other service reads; algorithms, hashes and timers the founder set no number for; endpoints only our web UI calls (before B4.15); test data and fixtures; the wording of a human-readable message.
- **9.3** Input cost (slot 3, conventions 7.11): what costs most here is LLM tokens and load on the single MT5 terminal, so an input that reads MT5 says how many requests, and only for bars the Parquet cache lacks.
- **9.4** Interview, "In this project, check" (slot 4):

  | Category | In this project, check |
  |---|---|
  | **Data & loading** | MT5 through the bridge (one terminal, so fetch only what the Parquet cache lacks), the cache, SQLite, backtest results, trader text; volume, time range, time zone, symbol and timeframe |
  | **Display & sorting** | Report, API or MCP response, chat message, CLI output; units, rounding, sort order; every number comes from a backtest result |
  | **Interactions** | The users are the trader, the admin, and the assistant acting for a trader. Starting or stopping live runs never reaches the `assistant` MCP access; one trader never sees another's data |
  | **State & persistence** | `runs/<run_id>/` is never rewritten; SQLite indexes runs; per-trader isolation; what survives a restart or redeploy |
  | **Feedback** | What the trader or admin reads |
  | **Edge cases** | No data or gaps, weekends and holidays, DST, MT5 or bridge down, non-demo account, huge range, concurrent runs, bad config, untrusted text |

- **9.5** EARS examples (slot 5, conventions 7.10):

  | Vague | EARS |
  |---|---|
  | "Should work for long date ranges" | WHEN a run needs bars outside the Parquet cache, `bt run` shall request only the missing bars from MT5 and read the rest from the cache. |
  | "Mustn't crash if MT5 is down" | IF the MT5 bridge does not answer within 10 s, THEN `bt run` shall exit 1 with a message that names MT5 as unavailable, and write no run record. |
  | "Show useful stats" | The run viewer shall show net profit, maximum drawdown and win rate, each computed from the run's trades. |
  | A run shall renew its entry every 10 s, and entries not renewed for 60 s are ignored (B4-jobs AC-19) | IF a run is killed by the kernel, THEN its memory shall stop counting within 60 s **[P]**. |
  | … answer 422 with `detail` `no strategy config <type>/<name>`, … (B4-jobs AC-4) | IF the strategy config is missing or invalid, THEN the API shall answer 422 with a `detail` that names the config path and what is wrong with it, and store no job. |

- **9.6** Stage `done` (slot 6, conventions 4.1): deployed and running on the server, not just locally. The founder runs `./deploy.sh server`; the main session checks the stage's "Done when" there (`./status.sh server` and the checks it names), then sets the stage's row in `roadmap.md` §7.
