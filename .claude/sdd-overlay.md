# sdd overlay

This repo's settings for the sdd flow: the project slots of conventions 1.3 (the `sdd` plugin's `docs/conventions.md`, cited as `conventions <n.n>`). It adds to the rules there and never changes one. Cited as `overlay <n.n>`. The docs layout and ID prefixes are in `docs/README.md`; what `done` means for a stage is in the root `CLAUDE.md`.

Items keep the numbers they had in `docs/README.md` until 2026-12-25, so an older `docs/README.md 9.<n>` means `overlay 9.<n>`.

## 9. Project slots

- **9.2** Contract (slot 1, conventions 7.12).
  - Contract: the `assistant` project and MCP clients; the versioned REST API from B4.15 on (before it, only an endpoint a spec's decision names as contract); CLI commands, options, exit codes and any output a script or the founder's procedure parses; files and config formats that people write or that outlast a code version (strategy configs, `runs/<run_id>/`, the Parquet cache layout, `.env.example` variables); what the trader or admin sees and does, at the level of what they see, not how it is drawn.
  - Not contract: process and thread model, module placement, function and class names; SQLite tables and columns no other service reads; algorithms, hashes and timers the founder set no number for; endpoints only our web UI calls (before B4.15); test data and fixtures; the wording of a human-readable message.
- **9.3** Input cost (slot 2, conventions 7.11): what costs most here is LLM tokens and load on the single MT5 terminal, so an input that reads MT5 says how many requests, and only for bars the Parquet cache lacks.
- **9.4** Interview, "In this project, check" (slot 3):

  | Category | In this project, check |
  |---|---|
  | **Data & loading** | MT5 through the bridge (one terminal, so fetch only what the Parquet cache lacks), the cache, SQLite, backtest results, trader text; volume, time range, time zone, symbol and timeframe |
  | **Display & sorting** | Report, API or MCP response, chat message, CLI output; units, rounding, sort order; every number comes from a backtest result |
  | **Interactions** | The users are the trader, the admin, and the assistant acting for a trader. Starting or stopping live runs never reaches the `assistant` MCP access; one trader never sees another's data |
  | **State & persistence** | `runs/<run_id>/` is never rewritten; SQLite indexes runs; per-trader isolation; what survives a restart or redeploy |
  | **Feedback** | What the trader or admin reads |
  | **Edge cases** | No data or gaps, weekends and holidays, DST, MT5 or bridge down, non-demo account, huge range, concurrent runs, bad config, untrusted text |

- **9.5** EARS examples (slot 4, conventions 7.10):

  | Vague | EARS |
  |---|---|
  | "Should work for long date ranges" | WHEN a run needs bars outside the Parquet cache, `bt run` shall request only the missing bars from MT5 and read the rest from the cache. |
  | "Mustn't crash if MT5 is down" | IF the MT5 bridge does not answer within 10 s, THEN `bt run` shall exit 1 with a message that names MT5 as unavailable, and write no run record. |
  | "Show useful stats" | The run viewer shall show net profit, maximum drawdown and win rate, each computed from the run's trades. |
  | A run shall renew its entry every 10 s, and entries not renewed for 60 s are ignored (B4-jobs AC-19) | IF a run is killed by the kernel, THEN its memory shall stop counting within 60 s **[P]**. |
  | … answer 422 with `detail` `no strategy config <type>/<name>`, … (B4-jobs AC-4) | IF the strategy config is missing or invalid, THEN the API shall answer 422 with a `detail` that names the config path and what is wrong with it, and store no job. |
