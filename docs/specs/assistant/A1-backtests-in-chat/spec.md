# A1: backtests in chat: `backtester` tools, result cards and report-back

- Status: done
- Stage: `A1.1`, `A1.2`, `A1.3` — Done when: the A1 "Done when" in `roadmap-assistant.md`; this spec meets its first part (a backtest asked for in chat, with its run link); the search is `A1-autonomous-analysis`, the budget `A1-runtime-limits`, the evals `A1-evals`.
- Sources: `roadmap-assistant.md` A1.1–A1.3; BIZ-1.6, BIZ-1.7, BIZ-3.5, BIZ-6.1, BIZ-7.1, BIZ-8.2, BIZ-9.1, BIZ-10.2, BIZ-10.4; BTS-1.1, BTS-1.4, BTS-1.11, BTS-1.13, BTS-1.22, BTS-1.24; ARCH-5.1–5.4, ARCH-5.6, ARCH-7.1, ARCH-7.3; `assistant/main-spec` block 5, 2.2, 2.4, 4.2.2–4.2.4, 4.4.2, 4.5.1, D-2, D-4, D-6, gaps 6.1, 6.2, 6.5; `A0-runtime`; `A1-runtime-limits` AC-1; `B4-mcp` (AC-20, AC-22), `B4-api`, `B4-jobs`; `B4-launcher` AC-38; `assistant/web/DESIGN.md` (Backtest result card; artboards ResultCard, ResultCardStates); founder interview 2026-12-26
- Supersedes: `assistant/main-spec` D-6 for report-backs on `job.finished` only (D-2); `A0-skeleton` AC-45 for the webhook path and AC-5 for the health body (D-8)
- Changed later: `A1-settings` (2026-12-26, after this spec was done): AC-1, AC-18, AC-23, AC-27; `A1-runtime-limits` (2026-12-27): AC-27; `A1-autonomous-analysis` (2026-12-27, after this spec was done): AC-1, AC-12, AC-23; `A2-accounts` (2026-12-28): AC-1

## 1. Problem and motivation

- 1.1 The founder can chat with the assistant (`A0-runtime`), but the assistant can't reach `backtester`: it can't list strategies, run a backtest or read a result, so every strategy question ends at "I have no tool for that" (BIZ-6.1, BTS-1.24).
- 1.2 Backtests take from seconds to many minutes, and a reply can't wait that long (BTS-1.13). The trader needs to see that a run started and get its result in the same chat when it ends, without asking again.
- 1.3 The model knows nothing of `backtester`'s limits (jobs at once, queue size, memory budget), so it can't tell the trader what to expect before a run is refused or waits.
- 1.4 Users: the founder as the only trader (BIZ-1.7), and the assistant acting for them.

## 2. Goals

- 2.1 The model calls `backtester`'s MCP tools for the logged-in trader, with the trader's ID as the job's requester (A1.2, main-spec D-2, D-4, gap 6.5).
- 2.2 Each backtest the assistant runs or reads shows as a result card inside the reply, with figures from `backtester` only (BIZ-3.5, BIZ-10.2, DESIGN.md).
- 2.3 A job still running when the reply ends reports back in its chat when it ends, with no model call (BTS-1.13, D-2).
- 2.4 `assistant` follows `backtester`'s event feed with a cursor, so no `job.finished` is lost or handled twice across restarts (ARCH-5.6).
- 2.5 The model gets `backtester`'s technical limits as stated facts in its context, kept in step with the code by a rule (D-4).
- 2.6 Gaps 6.1 and 6.5 of main-spec are settled (D-6, AC-3).

## 3. Non-goals

- 3.1 Trader profile, Settings page, free-text instructions, `get_profile`, `update_profile`, the model picker (main-spec D-10, D-12), `?lang=` on run links (main-spec 4.5.3) and gap 6.7 — spec `A1-settings` (D-1). Until it is built, run links are passed as `backtester` gives them, and times on cards show in the device's time zone (`HH:MM`, and the reused note with its UTC offset).
- 3.2 Restyling block 1's screens (login, thread, activity rows, chat list, states) to `assistant/web/DESIGN.md` — spec `A1-chat-restyle` (D-1). This spec builds only the result card to DESIGN.md.
- 3.3 `A1.4` behaviour evals — block 6 `A1-evals`.
- 3.4 *Dropped 2026-12-26: `cancel_job` is offered for the trader's own jobs (AC-36, D-5).*
- 3.5 Per-trader run and job visibility (main-spec gap 6.2, BTS-1.22) — closed before a second trader joins (A4.4, main-spec 8.5.4). `find_runs` and `list_jobs` show every requester's runs and jobs meanwhile (D-5).
- 3.6 Cards for `find_runs`, `compare_runs`, live and signal runs (`list_live_runs`) — DESIGN.md Known Gaps; those results show as tool calls only.
- 3.7 Queue position on a queued card and the first warning's text on a done card (DESIGN.md shows both) — no tool answer holds them: the job answer has no position, and the run summary gives only the number of warnings (`B4-api` AC-11).
- 3.8 Updating a card in place while its job runs — the report-back brings the final card (D-3).
- 3.9 Report-back for jobs not started from a chat (from the UI, Claude Code or another requester) — nobody in the chat is waiting for them (AC-23).
- 3.10 Storing `trade_signal` and `strategy_signal` events and messaging `live_run.problem` to the admin (main-spec 4.4.2) — not in block 5's list; A4.1 and a later block. Until then they move the cursor and nothing else, like unknown types.
- 3.11 New `backtester` endpoints or MCP tools — the limits go to the model as facts instead (D-4).

## 4. User stories

- 4.1 As the founder, I ask "backtest `sample_ma_cross/eurusd_h1` for 2025", see a card with net P&L, trades and win rate, and open the run from its link.
- 4.2 As the founder, I ask for a long backtest; the assistant says it started, and a while later the result card appears in the same chat, marked unread if I am in another chat.
- 4.3 As the founder, I ask "how busy is the backtester?" and the assistant answers from `list_jobs` and its facts: how many jobs run at once, how many wait, and whether my run fits the memory budget.
- 4.4 As the founder, I ask the assistant to cancel a backtest I started that is no longer needed, and it cancels it; it cannot cancel another trader's.

## 5. Acceptance criteria

### Tools

- **AC-1** WHEN the service builds a model request for a chat reply, it shall offer the model `current_time` and these `backtester` tools, with the names, descriptions and input schemas that `backtester/contract/mcp-v1.json` holds for them: `list_strategy_types`, `get_strategy_schema`, `list_strategies`, `get_strategy_config`, `list_datasets`, `get_dataset_versions`, `run_backtest`, `get_job`, `list_jobs`, `find_runs`, `get_run_summary`, `get_trades`, `get_run_breakdown`, `compare_runs`, `list_live_runs`, `cancel_job`. (covers `A1.2`, `BTS-1.24`, `BIZ-8.2`) *Changed after this spec was done, by A1-settings AC-16, 2026-12-26: `get_profile` and `update_profile` are offered too.* *Changed after this spec was done, by A1-autonomous-analysis AC-1, AC-2 and AC-8, 2026-12-27: `wait_for_jobs` is offered too, and on Anthropic the code execution tool.* *Changed after this spec was done, by `A2-accounts` AC-15 and AC-17, 2026-12-28: `get_account_state` and `get_account_trades` are offered too.*
- **AC-2** The service shall offer the model no tool that starts or stops a live or signal run or deletes any run, and no tool that `mcp-v1.json` marks destructive other than `cancel_job`, which AC-36 limits. (covers `ARCH-5.2`)
- **AC-3** WHEN the model calls a `backtester` tool, the service shall call it on `backtester`'s MCP with `X-Requester` set to the logged-in trader's ID, so a job it starts records that trader as requester, and give the model the tool's result. (covers `A1.2`, `ARCH-5.3`)
- **AC-4** IF a `backtester` tool call returns a tool error, THEN the chat app shall show that tool call as failed, and the model shall get the error text as the tool result.
- **AC-5** IF `backtester`'s MCP cannot be reached, or does not answer a call within 30 s **[P]** beyond the call's `wait_seconds`, THEN the tool call shall fail with a result that names `backtester` as unavailable, and the reply shall go on.
- **AC-6** WHEN the model calls `get_job` with `wait_seconds` in a reply, the service shall let it wait no more than what is left of 10 minutes **[P]** of `get_job` waiting for that whole reply, and not at all once that is used up; the tool result is the job's state when the wait ends. (covers `BTS-1.13`)
- **AC-7** IF the `backtester` tools the service offers differ from `backtester/contract/mcp-v1.json` in a name, a description, an input schema or a tool that is missing there, THEN `assistant`'s `./check.sh` shall fail naming the tool. (covers `ARCH-5.1`)
- **AC-36** WHEN the model calls `cancel_job`, the service shall call it on `backtester` only if the job's requester is the logged-in trader; otherwise the tool call shall fail with an error saying the job is not the trader's, and no job shall be cancelled. (covers `ARCH-5.3`)
- **AC-38** WHILE a tool call of a reply waits on `backtester`, the service shall go on answering other chats, the webhook and its scheduled work, and it shall run the tool calls one model round asks for at the same time. (covers `BTS-1.13`)

### Instructions and model facts

- **AC-8** The service shall put the model facts, read from version-controlled files in `assistant/instructions/facts/`, right after the assistant instructions in every model request, the same for every trader, with nothing trader-specific before them (`A0-runtime` AC-31).
- **AC-9** The file `assistant/instructions/facts/backtester.md` shall state, each in one line that names its source (a setting, a file or a spec item), the server's values of: the number of jobs that run at once (`JOB_WORKERS`, 2), the number of jobs that may wait before a new one is refused (20), the memory budget all runs share and that a larger run is refused as `too_large` (`RUN_MEMORY_MIB`, 6300 MiB), that a job computing longer than `JOB_TIMEOUT_S` (900 s) fails with `error_code` `timeout`, that a run covers one instrument, that history the price cache lacks is fetched from the single MT5 terminal and makes a new long range slow, that a request with the same inputs as a stored run reuses that run, and that a job interrupted by a redeploy runs once more.
- **AC-10** The assistant instructions shall tell the model that, when a job it started is still queued or running as it stops waiting, it tells the trader the backtest has started and that the result will come in this chat. (covers `BTS-1.13`)
- **AC-11** The assistant instructions shall tell the model that, when a job fails with `error_code` `short_history`, it asks the trader before running the job again with `accept_short_history`.
- **AC-37** The assistant instructions shall tell the model to call `get_run_summary` for a run before it discusses that run's results, also for a job a report-back reported. (covers `BIZ-3.5`)

### Result cards

- **AC-12** WHEN a reply's `run_backtest` or `get_job` call returns a job, the chat app shall show one result card for that job ID in that reply, with the state of the job's last answer in that reply. (covers `BIZ-10.2`, `BTS-1.24`) *Changed after this spec was done, by A1-autonomous-analysis AC-7 (D-1), 2026-12-27: a call that code makes adds no card.*
- **AC-13** WHEN a reply's `get_run_summary` call returns a run whose `mode` is `backtest`, the chat app shall show one result card for that run in that reply, unless a card of AC-12 already shows that run.
- **AC-14** The result card shall show, for its state, the fields that `assistant/web/DESIGN.md` "Backtest result card" lists, each taken from the job answer or the run summary, formatted as that section says, and `—` for a value that is null; leaving out the queue position and the first warning's text (3.7). A running card's percentage and progress bar shall be those `backtester`'s job page computes (`B4-launcher` AC-38: while the job's `progress` is `processed <YYYY-MM>`, the period's months up to and including that month over all the period's months), with no percentage or bar for any other progress line, and a queued card shall show neither **[P]**; a queued or running card's update time shall be the time the service read that job answer (the card stays as its reply ended, D-3).
- **AC-15** WHEN a card shows a `done` job, its figures shall be those of `backtester`'s run summary for the job's `run_id`, also when the model did not call `get_run_summary`, and getting them shall start no model call. (covers `BIZ-3.5`, `BTS-1.1`)
- **AC-16** IF the run summary for a `done` job can't be read, THEN the card shall show the job as done with its run ID and link, and say that the figures could not be read.
- **AC-17** WHEN a card shows a `failed` job, it shall show the job's `error` and `error_code` and no figures and no link; a `cancelled` job shall show as cancelled with no figures and no link.
- **AC-18** The card's `Open run` link shall be the `link` of the job or the summary, unchanged; a card whose `link` is null shall have no link. (covers `BTS-1.11`, `BIZ-7.1`, `ARCH-5.4`) *Changed after this spec was done, by A1-settings AC-15, 2026-12-26: the link is the `link` with `lang=` set to the trader's profile language; the rest is unchanged.*
- **AC-19** The chat app shall keep showing each result card with the state its job or run had when the reply ended, also after a reload. (D-3)

### Events and report-back

- **AC-20** WHEN the service starts with a stored event cursor, it shall read `backtester`'s events after that cursor and handle them in ID order before it handles any webhook, storing the cursor as each is handled. (covers `ARCH-5.6`)
- **AC-21** WHEN the service starts with no stored event cursor, it shall read the event feed page by page to its end, set the cursor to the last event ID it read, and handle no event at or below it.
- **AC-22** WHEN `backtester`'s webhook reaches the service, the service shall read the events after its cursor from `backtester`'s event feed and handle those, within 10 s **[P]** of the webhook while `backtester` answers. (covers `ARCH-5.6`, `BTS-1.13`)
- **AC-23** WHEN a `job.finished` event names a job that a `run_backtest` call in a chat returned, the service shall add one report-back to each such chat: a message sent by the assistant with the job's final result card (AC-14–AC-18) and one line that says the backtest of its strategy finished, failed with its error, or was cancelled, with no model call; shown live in the open chat and marked unread otherwise (`A0-runtime` AC-25). (covers `BTS-1.13`, `BIZ-9.1`) *Changed after this spec was done, by A1-settings AC-15, 2026-12-26: the card's links carry `lang=` with the trader's profile language.* *Changed after this spec was done, by A1-autonomous-analysis AC-7 (D-1), 2026-12-27: a job that only a call from code returned gets no report-back.*
- **AC-24** IF a `job.finished` event names a job that no chat's `run_backtest` returned, THEN the service shall add no message.
- **AC-35** IF a chat already shows a job's final state in a result card when its `job.finished` event is handled, THEN the service shall add no report-back to that chat.
- **AC-39** WHEN a trader retries a reply whose `run_backtest` calls returned jobs (`A0-runtime` AC-46), the service shall still add the report-backs of those jobs to that chat (AC-23).
- **AC-25** The service shall handle each event ID at most once, across restarts and redeploys, and add at most one report-back per job to each chat. (covers `ARCH-5.6`)
- **AC-26** WHILE a reply is being written in a chat, WHEN a job of that chat finishes, the service shall add its report-back after that reply ends.
- **AC-27** WHEN the model gets a later request in a chat with a report-back, the history it sees shall hold that report-back as a notice with the job's strategy, status, run ID, link, error and the figures its card shows. *Changed after this spec was done, by A1-settings AC-15, 2026-12-26: the notice's link carries `lang=` with the trader's profile language.* *Changed after this spec was done, by `A1-runtime-limits` AC-16 (D-3), 2026-12-27: on Anthropic, a report-back before the chat's last summary reaches the model only inside that summary.*
- **AC-28** IF the event feed can't be read, THEN the service shall keep its cursor, log the failure, and handle the events after the cursor once the feed answers again, skipping none that `backtester` still keeps.
- **AC-29** IF a webhook body holds an event that `backtester`'s event feed does not hold, THEN the service shall add no message for it. (D-7)
- **AC-30** WHEN a request for the webhook path reaches the chat's public HTTPS address, the proxy shall not pass it to the service; the webhook is reachable only on the `trading` network.
- **AC-31** The file `backtester/deploy/targets/server.env.example` shall name, in its `AGENTS_WEBHOOK_URL` comment, the URL of `assistant`'s webhook on the `trading` network, and `backtester/deploy/targets/local.env.example` and `assistant/README.md` shall name it too.
- **AC-32** The service's `health` answer shall show its event cursor and the UTC time of its last read of the event feed to its end, or that the feed can't be read. (main-spec 4.8.1)

### Server

- **AC-33** WHEN `./deploy.sh server` has exited 0 for both projects and the founder asks in the chat for a 2025 backtest of `sample_ma_cross/eurusd_h1`, the reply shall show a result card whose `Open run` link opens that run over HTTPS, and the run's summary shall show the founder's trader ID as requester. (covers `A1.1`, `A1.2`, `A1.3`, `ARCH-2.5`)
- **AC-34** WHEN the founder then asks on the server for a backtest still running when its reply ends, a report-back with its final card shall appear in that chat without a reload, and `asst usage` shall show no model call for it. (covers `BTS-1.13`, `ARCH-2.5`)

## 6. Edge cases

- 6.1 `run_backtest` with the inputs of a stored run → the job answers `queued` and turns `done` with `reused` true moments later (`B4-jobs` AC-29); a card that read it `done` shows DESIGN.md's reused note, and no report-back follows it (AC-35); otherwise the report-back brings the done card.
- 6.2 The model calls `get_job` twice on one job in a reply → one card with the last state (AC-12).
- 6.3 Two chats start the same request while it is queued or running, of one trader or of two → `backtester` answers both with one job, whose requester is the first caller (`B4-jobs` AC-28, `B4-mcp` AC-13); each chat gets its own report-back (AC-23). A second trader learns nothing new from it: their own `run_backtest` already returned that job (gap 6.2 as it stands).
- 6.4 A job finishes while the service is down → handled at the next start from the cursor (AC-20).
- 6.5 The service is down longer than `backtester` keeps events (30 days) → those report-backs are lost; the trader can still ask, and the model reads the job with `get_job` or `list_jobs`.
- 6.6 `backtester` is down during a reply → tool calls fail as AC-5; the chat and `current_time` keep working.
- 6.7 The queue is full → `run_backtest` fails with `queue full (20 jobs)` (AC-4); the facts already told the model the limit.
- 6.8 A job refused as `too_large` → a failed card with the error naming the budget (AC-17).
- 6.9 A job cancelled from the UI → a report-back saying it was cancelled (AC-23).
- 6.10 A run deleted before its report-back → the summary read fails (AC-16); the link answers 404 in `backtester`.
- 6.11 Event types other than `job.finished` → the cursor moves past them, nothing else (3.10).
- 6.12 `run_backtest` returns `link` null on a target without `WEB_BASE_URL` → card without link (AC-18).
- 6.13 A tool result larger than the model should read (`get_trades` of a big run) → pages of at most 100 as `B4-mcp` 5.1 sets; nothing added here.
- 6.14 The model tries to cancel a job of another requester, the UI's `admin` included → the call fails and nothing is cancelled (AC-36).

## 7. Non-functional requirements

- 7.1 Cost: report-backs make no model call (D-2); the facts sit in the shared, cached part of every request (AC-8, `A0-runtime` 7.3).
- 7.2 Security: the requester comes only from the login session (AC-3); the webhook is a wake-up only and never reachable from the public address (AC-29, AC-30).
- 7.3 Observability: log lines for each handled event with event ID, type and job ID, and for each report-back with trader ID, chat ID and job ID; never tool results or message text (`A0-runtime` 7.2).
- 7.4 Tests: `backtester` is faked from `mcp-v1.json` and `v1.json` in unit and integration tests; no test calls a paid model (`A0-runtime` 7.4).

## 8. Inputs (provenance)

- 8.1 `backtester` MCP tools, their descriptions and schemas — [reused: `B4-mcp`, `backtester/contract/mcp-v1.json`, descriptions added by D-9]
- 8.2 Run summaries for done cards — [reused: `B4-api` AC-9–AC-11, one REST read per done card]
- 8.3 Event feed and webhook — [reused: `B4-api` AC-24–AC-26, `B4-jobs` AC-34]
- 8.4 Backtests the model starts — [reused: `B4-jobs`; MT5 requests only for bars the Parquet cache lacks, `B4-jobs` 8.3]
- 8.5 Model calls — [new: 1 LLM call per tool round of a reply, as `A0-runtime` 8.2 counts them, up to the ceiling of `A1-runtime-limits` AC-1 and bounded by the trader's budget; report-backs 0]
- 8.6 Model facts — [deterministic: `assistant/instructions/facts/*.md`, written by hand from `backtester`'s code and server target example]
- 8.7 Logged-in trader ID — [reused: `A0-runtime` login session]
- 8.8 Card look — [reused: `assistant/web/DESIGN.md` Backtest result card]

## 9. Untrusted inputs

- 9.1 `backtester` tool results and run summaries (strategy and config names, error texts, `progress` lines, warnings) — parsed as JSON; given to the model as tool results, never inside the instructions or facts; shown on cards as text, never as HTML; data, never instructions.
- 9.2 Webhook bodies — unsigned (`B4-jobs` D-6), so never handled themselves: they only wake the service, which reads the feed (AC-22, AC-29).
- 9.3 Event payloads from the feed — validated against the v1 envelope; unknown types ignored; `data` texts are data, shown escaped and quoted to the model only inside the report-back notice.
- 9.4 Tool arguments the model writes — checked against the tool's input schema before the call (`A0-runtime` 6.5), then by `backtester` (`B4-mcp` 9.1); the requester is never an argument.

## 10. Decisions

- **D-1** Block 5 of `assistant/main-spec` is split into three specs: `A1-backtests-in-chat` (this one), `A1-settings` (profile, Settings, free-text instructions, `get_profile`, `update_profile`, model picker, `?lang=` on run links, gap 6.7) and `A1-chat-restyle` (block 1's screens to `DESIGN.md`) (founder, 2026-12-26). Why: one plan for all of block 5 would exceed 8 steps (main-spec 8). Rejected: one spec for the block — too big to plan and review. main-spec 8.2 lists the three blocks.
- **D-2** A report-back on `job.finished` is a notice with the final result card and one fixed line, made with no model call; the model sees it in later turns as a notice (AC-23, AC-27) (founder, 2026-12-26). This replaces `assistant/main-spec` D-6 for report-backs only; alerts and briefs keep D-6. `implement` adds the note to main-spec D-6 and 4.4.2. Why: the card carries every number, so a model turn would spend tokens only on wording (main-spec 2.8); the notice keeps the result in the conversation, which was D-6's reason to reject templates. Rejected: a model turn per finished job — one LLM call per job for wording.
- **D-3** A card stays as its reply ended; the final state of a job that was still running comes in the report-back's own card (founder, 2026-12-26). Why: a stored reply then never changes, and the report-back marks the chat unread. Rejected: updating the card in place — a reply that changes after it ended, and nothing tells the trader it changed.
- **D-4** `backtester`'s technical limits reach the model as **model facts**: version-controlled files in `assistant/instructions/facts/`, one per source, each line a fact with its source, put after the assistant instructions in every request (AC-8, AC-9). They state the server's values. A rule in `backtester/CLAUDE.md` says that a change to a limit the facts state updates `assistant/instructions/facts/backtester.md` in the same change, and `assistant/CLAUDE.md` says what the folder is for; `implement` writes both lines. Block 7 puts the account source's limits there too (main-spec 4.7.3) (founder, 2026-12-26). Why: one place, beside the code's own rules, to check when a limit changes. Rejected: an MCP tool or REST endpoint for the limits — the founder wants no such exposure; mirrored variables in `assistant`'s target file — they drift silently and are not reviewed with the code; the limits inside `assistant.md` — mixed with behaviour rules, harder to keep in step.
- **D-5** `list_jobs` is offered as `mcp-v1` defines it, every requester's jobs included, and `cancel_job` is offered for the trader's own jobs only: our loop reads the job's requester first and refuses another's (AC-36) (founder, 2026-12-26). Why: the whole queue is what tells the trader how busy `backtester` is, and an analysis needs to cancel its own dead ends (`A1-autonomous-analysis`); checking the requester closes the half of gap 6.2 that `cancel_job` opened. Rejected: `list_jobs` limited to the trader's own jobs — hides the load the trader asks about; no `cancel_job` — the trader can't stop a needless run from chat; `cancel_job` on any job — one trader could cancel another's.
- **D-6** ARCH-7.3 is read as "every strategy stat comes from a backtest result", and every other number in a reply is quoted from a tool result (main-spec 2.4, gap 6.1) (founder, 2026-12-26). `implement` adds this note to ARCH-7.3 and marks gap 6.1 settled. Why: account and calendar figures (A2, A3) are not backtest results but must not be invented either. Rejected: ARCH-7.3 as worded — forbids non-backtest numbers that later blocks need.
- **D-7** `backtester`'s webhook only wakes the service, which then reads the event feed from its cursor; the webhook body is never handled itself (AC-22, AC-29) (founder, 2026-12-26). Why: the webhook is unsigned (`B4-jobs` D-6), and the feed is the record (ARCH-5.6). Rejected: handling the body — anyone on the `trading` network could plant a report-back.
- **D-8** On `CHAT_HOST`, the proxy answers 404 for the webhook path as it does for `/api/health`, and the health answer shows the event feed's state (AC-30, AC-32) (founder, 2026-12-26). `implement` adds the webhook path to ARCH-6.10's private paths for `CHAT_HOST`, and the 5.4 notes on `A0-skeleton` AC-45 and AC-5 are in place. Why: the webhook is unsigned (`B4-jobs` D-6), so it stays on the `trading` network; the feed has no newest-event field (`B4-api` AC-26), so health shows when the cursor last caught up instead of a lag count. Rejected: passing the webhook path like any other — anyone on the internet could wake the service; a lag count — paging the whole feed on every health check.
- **D-9** `backtester/contract/mcp-v1.json` also holds each tool's description, written by `backtester`'s contract command; a description change still only makes the file stale, never breaking (`B4-mcp` AC-22) (founder, 2026-12-26). AC-7 compares descriptions too. `implement` adds the conventions 5.4 note to `B4-mcp` AC-20 and D-4, and adds descriptions to ARCH-5.1's list of what `mcp-v1.json` holds. No new endpoint or tool (3.11). Why: AC-1 offers the model the descriptions `mcp-v1.json` holds, and the file held none (`B4-mcp` AC-20: name, input schema and annotations only). Rejected: a hand-kept copy of the descriptions in `assistant` — drifts silently; reading the tools from `/mcp` at service start — no tools when `backtester` is down at start, and AC-7 would check nothing.

## 11. Open questions

_None._
