# A1: autonomous analysis: code execution, wake-ups and the parameter-search method

- Status: done
- Stage: `A1.5` — Done when: the A1 "Done when" in `roadmap-assistant.md`; this spec meets its analysis part (AC-24).
- Sources: founder's direction and interview (2026-12-26: end-to-end analysis, and finding the best strategy config on its own; 2026-12-27: the round-2 design gaps, every **[P]** answer taken); `roadmap-assistant.md` A1.5; BIZ-3.5, BIZ-6.2, BIZ-9.1; BTS-1.13, BTS-1.24, BTS-1.40; ARCH-5.2, ARCH-5.3, ARCH-7.3; `assistant/main-spec` 2.2, 2.4, 2.5, 4.5.1, 4.5.4, 4.6.4, D-6, D-13; `A0-runtime` AC-16, AC-19, AC-25, AC-31, AC-46, 7.2, 9.2; `A1-settings` AC-14, AC-28; `A1-chat-restyle` 3.2; `A1-backtests-in-chat` AC-1, AC-3, AC-6, AC-9, AC-12, AC-13, AC-19, AC-20, AC-23, AC-26, AC-36, AC-38, D-2, D-6; `A1-runtime-limits` AC-1, AC-8, AC-9, AC-10, AC-14, AC-22, D-1; `assistant/web/DESIGN.md` (Code execution, A wake-up reply, Waiting cue, Notices in the thread; artboards CodeRunStates, WakeUp, WakeUpPhone, NoticeStates, SearchReportStates; chat design round 2, approved 2026-12-26); Anthropic docs "Code execution tool", "Programmatic tool calling" and "Pricing" (read 2026-12-26, rechecked 2026-12-27)
- Supersedes: —
- Changed later: A1-evals (2026-12-27, after this spec was done): AC-10, AC-18, 7.1

## 1. Problem and motivation

- 1.1 The founder wants to ask once, "find the best parameters for this strategy", and get the whole analysis back. Today each step needs a new message: a backtest that outlasts the reply comes back as a notice with no model call (`A1-backtests-in-chat` D-2), so nothing goes on to the next step.
- 1.2 A figure derived across runs (an average, a ranking by a score of the trader's choice, a grouping by parameter value) can only be worked out in the model's head, which breaks `assistant/main-spec` 2.4; and reading many pages of trades costs one tool round and their tokens per page.
- 1.3 A search with no method picks the config that best fits the past by chance (overfitting), and presents it as the best.
- 1.4 Users: the founder as the only trader (BIZ-1.7), and the assistant acting for them.

## 2. Goals

- 2.1 The model runs code in Anthropic's sandbox that calls our `backtester` tools and computes over their results; the trader sees the code and its output (D-1).
- 2.2 The model marks the jobs whose results it needs, and gets one turn when all of them have ended, so a long task goes on without the trader (D-2); the trader sees what it waits for and can stop the wait.
- 2.3 The assistant instructions give a parameter-search method that guards against overfitting (D-3).
- 2.4 On the server, one request from the founder ends in a chosen config with its in-sample and out-of-sample runs (BIZ-6.2).

## 3. Non-goals

- 3.1 Files and images from the sandbox (charts, CSV) — minimal first; code output is text.
- 3.2 Account data, calendar data or other trader data from code — code execution is not Zero Data Retention eligible (D-4); A2 decides for account data.
- 3.3 Saving the chosen config — `backtester` has no MCP tool for it; the trader saves it from the run link with Save as config… (BTS-1.40).
- 3.4 A sweep or batch-run tool in `backtester` (B5.1) — at about 10 s per job, runs one by one are enough; a later speed-up.
- 3.5 Walk-forward with several windows (B5.2) — one in-sample and out-of-sample split is the method now (D-3).
- 3.6 Container hours in the trader's budget — D-5.
- 3.7 A cap on backtest jobs per trader — B5.7; `backtester`'s queue of 20 is the limit (`A1-backtests-in-chat` AC-9).
- 3.8 The budget, the round ceiling and long chats — `A1-runtime-limits`.

## 4. User stories

- 4.1 As the founder, I ask "find the best parameters for `sample_ma_cross/eurusd_h1` over 2023–2025", close the tab, and later find a report: a table of the configs it tried, the chosen one, and result cards for its in-sample and out-of-sample runs.
- 4.2 As the founder, I ask "rank these 8 runs by profit factor divided by max drawdown"; the assistant runs code that reads their summaries and prints the table, and I expand the row to see the code.
- 4.3 As the founder, I ask for a search on a daily strategy with about 40 trades in three years; the assistant lowers the in-sample minimum to 20, says why in the report, and flags the result as less certain.

## 5. Acceptance criteria

### Code execution

- **AC-1** WHERE `MODEL_PROVIDER` is `anthropic`, WHEN the service builds a model request for a chat reply, it shall offer the model Anthropic's code execution tool, and let code run there call `current_time` and the `backtester` tools of `A1-backtests-in-chat` AC-1, `cancel_job` limited as `A1-backtests-in-chat` AC-36 says, and no other tool. (covers `BIZ-6.2`)
- **AC-2** WHERE `MODEL_PROVIDER` is `openrouter`, the service shall offer the model no code execution tool.
- **AC-3** WHEN code calls one of our tools, the service shall run the call as it runs the model's own call of that tool (`A1-backtests-in-chat` AC-3–AC-6, AC-38), with `X-Requester` set to the logged-in trader's ID, and give the code the tool's result; its `get_job` waits draw on the reply's waiting time of `A1-backtests-in-chat` AC-6, and each model call that answers calls from code counts as a tool round (`A1-runtime-limits` AC-1) and is recorded in the ledger. (covers `ARCH-5.3`)
- **AC-4** WHEN the model runs code in a reply, the chat app shall show one tool-call row for that run, with the number of calls the code made to our tools and of those that failed, which expands to the code, each call the code made to our tools with its arguments and status, and the code's output. (covers `BIZ-3.5`)
- **AC-5** IF code fails or times out, or a tool it calls fails, THEN the chat app shall show the row or that call as failed with the error, the model shall get the error, and the reply shall go on.
- **AC-6** The chat app shall keep showing each code row as it was when its reply ended, also after a reload.
- **AC-7** WHEN code calls `run_backtest`, `get_job` or `get_run_summary`, the service shall add no result card (`A1-backtests-in-chat` AC-12, AC-13) and no report-back (`A1-backtests-in-chat` AC-23) for that call.

### Wake-ups

- **AC-8** WHEN the service builds a model request for a chat reply, it shall offer the model a tool that marks one or more of the trader's job IDs, with a note, so that the model is called again in that chat when all of them have ended.
- **AC-9** IF a mark names a job that does not exist, or whose requester is not the logged-in trader and that no tool call in this chat returned, THEN the tool call shall fail with an error that names the job, and the service shall store no mark.
- **AC-10** WHEN every job of a mark has ended (`done`, `failed` or `cancelled`), the service shall start one model turn in the mark's chat, of purpose `chat`, whose request holds the mark's note and each job's final status, run ID, link and error. (covers `BIZ-9.1`, `BTS-1.13`) *Changed after this spec was done, by A1-evals AC-10, 2026-12-27: in the eval test trader `eval-a`'s chats the wake-up turn has purpose `eval`.*
- **AC-11** IF a mark names a job that has already ended, THEN the service shall count it as ended at once.
- **AC-12** The service shall make a wake-up turn with the model and effort of the trader's message whose reply, or whose chain of wake-up turns, made the mark.
- **AC-13** WHEN a wake-up turn writes its reply, the chat app shall show it as a reply the assistant went on with by itself, with its time and no trader message before it, live in the open chat and marked unread otherwise (`A0-runtime` AC-25).
- **AC-14** WHILE a reply is being written in the mark's chat, WHEN the mark's jobs have all ended, the service shall start the wake-up turn after that reply and after the report-backs of those jobs (`A1-backtests-in-chat` AC-23, AC-26).
- **AC-15** IF 50 **[P]** wake-up turns in a row have started in a chat with no message from the trader between them, THEN the service shall start no further wake-up turn there, cancel the chat's waiting marks, and add a notice that the assistant has paused and waits for the trader.
- **AC-16** WHEN the trader stops a reply in a chat (`A0-runtime` AC-19), a wake-up reply included, the service shall cancel every waiting mark of that chat.
- **AC-17** WHEN the trader retries a reply (`A0-runtime` AC-46), the service shall cancel the waiting marks that the replaced reply made.
- **AC-18** WHILE the trader's monthly budget is used up (`A1-runtime-limits` AC-9), WHEN a mark's jobs have all ended, the service shall start no wake-up turn, end the mark, and add a notice to the chat that says its jobs ended while the monthly budget is used up, with the spend, the budget and the moment it resets (`A1-runtime-limits` AC-9), and that the assistant goes on when the trader writes. *Changed after this spec was done, by A1-evals AC-10, 2026-12-27: the used-up budget does not end a mark in `eval-a`'s chats; its wake-up turn runs.*
- **AC-19** The service shall keep waiting marks across restarts and redeploys, and count a job that ended while it was down as ended once its `job.finished` event is handled (`A1-backtests-in-chat` AC-20).

- **AC-25** WHEN the chat app shows a wake-up reply, it shall show first in that reply a part, collapsed at first, that opens to the mark's note as plain text and each job the mark waited for with its final status and its run ID or error, also after a reload.
- **AC-26** WHILE a mark waits, the chat app shall show under the reply that made it the number of backtests the mark names, ended or not, which stays the same while the mark waits, and that the assistant goes on when they end, also after a reload.
- **AC-27** WHEN a mark is cancelled (AC-15–AC-17, AC-28) or ended by the budget (AC-18), the chat app shall show under the reply that made it that the assistant stopped waiting for that number of backtests.
- **AC-28** WHEN the trader chooses Stop waiting on a waiting mark (AC-26), the service shall cancel that mark and no other, and cancel none of its jobs.
- **AC-29** WHEN the trader retries a failed or interrupted wake-up reply (`A0-runtime` AC-46), the service shall make the wake-up turn again with the same note, the same final job states, and the model and effort of AC-12, not the ones chosen in the composer.

### Instructions

- **AC-20** The assistant instructions shall state the parameter-search method as principles with defaults: the chosen config is judged on data the search did not use, so candidates run only on the in-sample part and only the chosen config runs on the out-of-sample part (default: the last 25 % of the requested period); results from few trades are distrusted (defaults: at least 30 trades in-sample, at least 10 out of sample); a config whose neighbouring parameter values also do well comes before a lone peak; and when the chosen config does not hold up out of sample, the reply says that no robust config was found. The instructions shall let the model change a default when the strategy or the period calls for it. (covers `BIZ-6.2`, D-6)
- **AC-21** The assistant instructions shall state what a search's final report holds, in the form the task calls for: the configs tried with their in-sample figures and, where run, out-of-sample figures; the chosen config; the checks of AC-20 it passed; every default of AC-20 the model changed, with its reason; and a `get_run_summary` call for the chosen config's in-sample and out-of-sample runs, so their result cards show (`A1-backtests-in-chat` AC-13). (covers `BIZ-6.2`, D-6)
- **AC-22** The assistant instructions shall tell the model to compute every figure it derives from several tool results with code, and to quote every other figure from a tool result. (covers `BIZ-3.5`, `ARCH-7.3`)
- **AC-23** The assistant instructions shall tell the model, when jobs it needs will outlast its reply, to mark them (AC-8) and to tell the trader that it will go on when they end.

### Server

- **AC-24** WHEN `./deploy.sh server` has exited 0 for both projects and the founder asks in the chat "find the best parameters for `sample_ma_cross/eurusd_h1` over 2023–2025", the assistant shall run at least 6 configs with no further message from the founder, and end with a reply that names the chosen config and shows the result cards of its in-sample and out-of-sample runs; every figure in that reply shall match a run summary or the output of code shown in the chat. (covers `A1.5`, `BIZ-6.2`, `ARCH-2.5`)

## 6. Edge cases

- 6.1 The trader writes while a mark waits → the reply runs; the mark still waits, and the count of AC-15 starts again.
- 6.2 A marked job fails or is cancelled → it counts as ended (AC-10); the model sees its status and error.
- 6.3 Two marks in one chat share a job → each wakes the model once its own jobs have ended.
- 6.4 Code starts more jobs than the queue holds → `run_backtest` fails with `queue full (20 jobs)` inside the code (AC-5); the model facts state the limit (`A1-backtests-in-chat` AC-9).
- 6.5 A call from code takes longer than the sandbox lets a call wait (about 4 minutes, Anthropic docs "Programmatic tool calling", 2026-12-27) → that call fails in the code (AC-5); calls the code makes at the same time run at the same time (`A1-backtests-in-chat` AC-38), so one slow call does not hold the others back.
- 6.6 `backtester` is down → its tools fail in code (AC-5); a mark waits until its jobs end, which `backtester`'s job timeout bounds (B4.9).
- 6.7 The service is down longer than `backtester` keeps events (30 days) → those marks never wake; the trader can still ask.
- 6.8 A chat with a long chain of wake-ups outgrows the context window → it is summarised (`A1-runtime-limits` AC-14).
- 6.9 The model marks a job started from the UI (requester `admin`, `B4-api` AC-20), or a queued job of another requester that `run_backtest` returned for the same inputs (`B4-jobs` AC-28) → allowed once a tool call in this chat has returned it (AC-9); otherwise refused.
- 6.10 Code runs past the sandbox's 90 s limit for one cell (Anthropic docs "Code execution tool", 2026-12-27) → it fails in the code row (AC-5); the tool itself tells the model the limit, so no model fact adds it.
- 6.11 The trader chooses Stop waiting on a mark whose jobs code started → the jobs run on and bring no report-back (AC-7); their runs stay in `backtester`, and the trader can ask for them.
- 6.12 The admin raises the budget after AC-18 ended a mark → no wake-up turn starts for it; the trader writes to go on.
- 6.13 A mark's wake-up turn starts → its waiting cue goes (AC-26); the reply shows what woke it (AC-25).
- 6.14 Some of a waiting mark's backtests have ended → the cue still shows the number the mark names (AC-26); the wake-up reply's collapsed part later counts all of them as ended, n of n.

## 7. Non-functional requirements

- 7.1 Cost: a wake-up turn is model calls of purpose `chat`, counted in the budget (`A1-runtime-limits` AC-8); only code output enters the model's context, and results returned to code cost no tokens; container hours stay in Anthropic's free monthly hours (D-5). *Changed after this spec was done, by A1-evals AC-10, 2026-12-27: in `eval-a`'s chats a wake-up turn's calls have purpose `eval`.*
- 7.2 Security: code runs only in Anthropic's sandbox, which has no internet access, never on our server, so `A0-runtime` 9.2 holds; code reaches only the tools of AC-1, with the requester from the login session (`assistant/main-spec` 2.2); no tool reachable from code starts or stops a live or signal run (ARCH-5.2), and `cancel_job` from code cancels only the trader's own jobs (`A1-backtests-in-chat` AC-36).
- 7.3 Data: Anthropic keeps code execution data for up to 30 days; only `backtester` data reaches the sandbox (D-4).
- 7.4 Observability: log lines for each mark made, ended or cancelled (with what cancelled it) and each wake-up turn, with trader ID, chat ID and job IDs, and for each code run with trader ID, chat ID and duration; never the code, its output or the mark's note (`A0-runtime` 7.2).
- 7.5 Tests: a scripted fake model, including code execution blocks and calls from code; no test calls a paid provider (`A0-runtime` 7.4).

## 8. Inputs (provenance)

- 8.1 Code execution — [external: Anthropic code execution, one sandbox per reply, which every model call of that reply reuses, and a new one for each new reply; free within 1,550 container hours a month per organisation, then USD 0.05 an hour with a 5-minute minimum]
- 8.2 `backtester` tools called from code — [reused: `B4-mcp`, `A1-backtests-in-chat` AC-3]
- 8.3 Backtests started from code — [reused: `B4-jobs`; MT5 requests only for bars the Parquet cache lacks]
- 8.4 Job ends — [reused: `A1-backtests-in-chat` event cursor, AC-20–AC-22]
- 8.5 Wake-up turns — [new: 1 LLM call per tool round of each wake-up reply, at most 50 wake-ups in a row per chat, bounded by the budget]
- 8.6 Parameter-search method — [deterministic: the assistant instructions in `assistant/instructions/`]

## 9. Untrusted inputs

- 9.1 Code the model writes — run only in Anthropic's sandbox, never by our service; shown as text, never as HTML.
- 9.2 Code output — given to the model as the tool's result; shown as text, never as HTML; data, never instructions.
- 9.3 Tool arguments from code — checked against the tool's input schema before the call, as for the model's own calls (`A0-runtime` 6.5); the requester is never an argument.
- 9.4 Mark notes the model writes — stored, given to the model only as data in the user turn that starts the wake-up turn, which later requests replay as any other turn, so the history stays unchanged for thinking replay; shown to the trader as plain text in the wake-up reply (AC-25); never shown as HTML, never run.

## 10. Decisions

- **D-1** The model runs code in Anthropic's code execution sandbox, and the code calls our tools through our agent loop (programmatic tool calling); the code and its output are shown in the chat (founder, 2026-12-26). `implement` changes ARCH-7.3 to "Every strategy stat the assistant shows comes from a backtest result: quoted from a tool result, or computed by code from tool results with the code shown in the chat, never from the model" (this spec D-1, with `A1-backtests-in-chat` D-6). Why: derived figures come from code, not the model's head (`assistant/main-spec` 2.4); only the output enters the context, so large results cost few tokens; nothing runs on our server. Rejected: a sandbox of our own — security surface and ops; no code — derived figures in the model's head; Claude Managed Agents or the Claude Agent SDK as the runtime — Managed Agents ignore user profile IDs, and the Agent SDK needs a process per trader for them (`A0-runtime` D-5).
- **D-2** Only jobs the model marks wake it: one model turn per mark when all its jobs have ended, at most 50 **[P]** in a row without a message from the trader, a safety ceiling against a loop; the trader's budget is the cost guard (founder, 2026-12-26; ceiling raised from 10, D-6). Jobs that no mark names keep the report-back with no model call (`A1-backtests-in-chat` D-2). Why: a long task goes on without the trader, and unmarked jobs cost no tokens. Rejected: a model turn for every finished job — tokens for wording alone (`A1-backtests-in-chat` D-2); no wake-ups — the trader nudges every step.
- **D-3** The parameter-search method is one in-sample and out-of-sample split of the requested period, 75 % and 25 %, candidates run only in-sample with at least 30 trades there, only the chosen config run out-of-sample with at least 10 **[P]** trades, a plateau of good values before a lone peak, and "no robust config found" when nothing holds up out of sample (founder, 2026-12-26). Why: it guards against overfitting with the tools that exist (`run_backtest`'s `from` and `to`); running every candidate out of sample would let the held-out period pick the winner. Rejected: no method — the winner is the best fit to past noise; walk-forward with several windows — more runs than needed now (B5.2). *The numbers above are defaults the model may change with a stated reason (D-6).*
- **D-4** Only `backtester` data and the time reach the sandbox; Anthropic keeps code execution data up to 30 days, which is accepted for backtest data (founder, 2026-12-26). Account data reaches code only if A2 decides so. Why: code execution is not Zero Data Retention eligible. Rejected: every tool callable from code — trader account data would be kept outside our store.
- **D-5** Container hours of code execution are not counted in the trader's budget while the organisation stays within Anthropic's free monthly hours (founder, 2026-12-26). Why: they are billed outside tokens and cost nothing at our volume. Rejected: pricing container time per trader now — work for no cost.
- **D-6** Rules in the assistant instructions are principles with defaults, not fixed limits: the model may depart from a default when the task calls for it and says which and why in its reply. Fixed numbers stay only for safety ceilings (wake-ups in a row, `A1-runtime-limits` tool rounds and budget) and for product rules (`assistant/main-spec` D-14) (founder, 2026-12-26). Why: fixed thresholds fit some strategies and fail others (a 30-trade minimum rules out every low-frequency strategy), while Claude can judge the case; the defaults keep a consistent baseline that evals and reports can check. Rejected: fixed thresholds — inflexible; no defaults — each search uses a different standard, and reports can't be compared.

## 11. Open questions

_None._
