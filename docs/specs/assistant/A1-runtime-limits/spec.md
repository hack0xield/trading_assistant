# A1: runtime limits: a budget per trader, a high round ceiling and long chats

- Status: approved
- Stage: `A1.6` — Done when: the A1 "Done when" in `roadmap-assistant.md`; this spec meets its budget part (AC-20).
- Sources: founder's direction and interview (2026-12-26: the assistant behaves like standard Claude, with as few limits as possible; 2026-12-27: all **[P]** answers accepted); `roadmap-assistant.md` A1.6; BIZ-1.7, BIZ-10.1, BIZ-10.6; ARCH-1.3, ARCH-7.1; `assistant/main-spec` 2.6, 2.8, 3.5.5, D-13; `A0-runtime` AC-18, AC-19, AC-22, AC-23, AC-25–AC-30, AC-43, 3.6, 3.8, D-7; `A1-settings` AC-14; `A1-chat-restyle` AC-19; `assistant/web/DESIGN.md` (How a reply ended, Notices in the thread, Compaction marker, Composer refusals; artboard NoticeStates; chat design round 2, approved 2026-12-26); Anthropic docs "Compaction overview" and "Compaction at a token threshold" (read 2026-12-26, rechecked 2026-12-27)
- Supersedes: `A0-runtime` AC-22 (20 tool rounds), AC-23 (a chat too long for the context window), non-goals 3.6 (per-trader caps) and 3.8 (compaction), and D-7's "per-trader caps come later" (D-1, D-3)

## 1. Problem and motivation

- 1.1 A reply ends after 20 tool rounds (`A0-runtime` AC-22). That number was a guess against a looping model, and it ends a long task halfway, far below what Claude does in Claude Code or claude.ai.
- 1.2 A chat that outgrows the model's context window must be left for a new one (`A0-runtime` AC-23), so a long analysis loses its thread.
- 1.3 Every model call is recorded per trader (`A0-runtime` D-7), but nothing caps it. Once replies run long and the assistant works on its own (`A1-autonomous-analysis`), the cost guard has to be a budget per trader, not small fixed limits.
- 1.4 Users: the founder as the only trader (BIZ-1.7), later traders, and the admin who sets their budgets.

## 2. Goals

- 2.1 A reply runs as long as its task needs, up to a high safety ceiling; the trader can stop it at any time (`A0-runtime` AC-18, AC-19).
- 2.2 Each trader has a monthly budget in USD; chat replies stop when it is used up, while alerts, briefs and warnings never stop (BIZ-10.6, D-2).
- 2.3 The trader is told when 80 % of the budget is used and when all of it is.
- 2.4 A long chat goes on: its older turns are summarised for the model, and the trader still sees the whole history.

## 3. Non-goals

- 3.1 The effort picker and the model picker — block 13 `A1-settings` (`assistant/main-spec` D-12).
- 3.2 Code execution, wake-up turns and the parameter-search method — `A1-autonomous-analysis`.
- 3.3 A usage panel in the chat app — minimal first; the notices of AC-10 and AC-11 and the admin's `asst usage` (`A0-runtime` AC-30) are enough for now.
- 3.4 Plans, payment and top-ups by the trader — BIZ-11.
- 3.5 Container hours of code execution in the budget — `A1-autonomous-analysis` D-5.
- 3.6 A cap on backtest jobs per trader — B5.7; `backtester`'s queue is the limit meanwhile (`A1-backtests-in-chat` AC-9).
- 3.7 Clearing old tool results from the model's view (context editing) — compaction (D-3) already keeps a chat inside the window.
- 3.8 Showing a chat's summary to the trader — it is written for the model; the marker of AC-15 says which turns reach the model as a summary (founder, 2026-12-27).
- 3.9 Telling the trader the budget is used up before they send — the refusal on send says it (AC-9), and Send stays on so a raised budget works at once (AC-13) (founder, 2026-12-27).

## 4. User stories

- 4.1 As the founder, I ask for a long analysis; the assistant works through dozens of tool rounds in one reply, and I press Stop if I change my mind.
- 4.2 As the admin, I set a trader's monthly budget with `asst`, and see their spending with `asst usage`.
- 4.3 As a trader, I see a notice when 80 % of my monthly budget is used; when it is all used, the chat tells me when it resets.
- 4.4 As the founder, I come back to a long chat days later; the assistant still knows what we found, and I still see every message.

## 5. Acceptance criteria

### Round ceiling

- **AC-1** WHEN the model asks for tools in a reply, the service shall run them and call the model again, unless the reply has made 500 **[P]** tool rounds, the trader stopped it (`A0-runtime` AC-19) or the budget ended it (AC-10).
- **AC-2** IF one reply reaches 500 **[P]** tool rounds, THEN the service shall end it with a notice in the reply that it stopped at the limit, and record the calls in the ledger.

### Budget

- **AC-3** WHEN the admin runs `asst trader set-budget <trader_id> <usd>`, the CLI shall store that monthly budget for the trader, print the trader's spend in the current month and the budget that now applies, and exit 0. (covers `BIZ-10.6`)
- **AC-4** WHEN the admin runs `asst trader set-budget <trader_id> default`, the CLI shall remove the trader's own budget, so the default of AC-5 applies, print as AC-3 does, and exit 0.
- **AC-5** WHERE a trader has no budget of their own, the service shall use `TRADER_MONTHLY_BUDGET_USD` from the target file; each `deploy/targets/*.env.example` shall list it, with `200` **[P]** in the server example.
- **AC-6** IF the trader ID is unknown, or the amount is neither `default` nor a number from 0 with at most two decimals, THEN `asst trader set-budget` shall exit 1 with a message that names the problem, and store nothing.
- **AC-7** IF `TRADER_MONTHLY_BUDGET_USD` is missing or not a number from 0, THEN the service shall not start, and its log shall name the setting.
- **AC-8** The service shall count a trader's spend in a month as the sum of the costs of that trader's ledger entries of every purpose whose call started in that calendar month in UTC, an incomplete entry (`A0-runtime` AC-43) counting the cost it holds; the start time is the one `asst usage` (`A0-runtime` AC-30) uses to place a call on a day, so the month's spend equals the total of `asst usage --from <first day> --to <last day>` for that month. (covers `BIZ-10.6`)
- **AC-9** WHILE a trader's spend in the current month is at or above their budget, WHEN the trader sends a message or a retry, the service shall start no model call and store nothing, and the chat app shall keep the message in the composer and say that the monthly budget is used up, with the spend, the budget and the moment it resets (00:00 UTC on the first day of the next month, shown in the trader's time zone as `A1-settings` AC-14 says).
- **AC-10** WHILE a reply is being written, IF a model call of that reply ends with the trader's spend at or above the budget, THEN the service shall start no further model call in that reply and end it with a notice that the monthly budget is used up, with the spend, the budget and the moment it resets (AC-9).
- **AC-11** WHEN a model call of purpose `chat` ends with the trader's spend in the current month at or above 80 % **[P]** of their budget and below the budget, and the trader has had no such notice this month, the service shall add a notice to that call's chat saying that 80 % of the monthly budget is used, with the spend, the budget and the moment it resets (AC-9).
- **AC-12** The service shall start model calls whose purpose is not `chat` whatever the trader's spend, and count their cost in the spend. (covers `BIZ-10.6`, `A0-runtime` D-7)
- **AC-13** WHEN the admin raises a trader's budget above their spend, the service shall answer the trader's next message with a reply, with no restart of the service.
- **AC-22** WHEN the budget has ended a reply (AC-10), the chat app shall show no Retry on that reply.

### Long chats

- **AC-14** WHERE `MODEL_PROVIDER` is `anthropic`, WHEN a chat's model request reaches 150,000 **[P]** input tokens, the service shall send the model a summary of the chat's older turns, written by the model, in place of those turns, and the reply shall go on.
- **AC-15** WHEN a chat's older turns are summarised, the chat app shall keep showing the chat's whole history, with a notice after the last summarised turn saying that the turns above it reach the assistant as a summary, also after a reload.
- **AC-16** WHEN a message is sent in a chat that has a summary, the service's model request shall hold that summary and the turns after it, not the summarised turns, also after a restart or redeploy of the service.
- **AC-17** WHEN a model call summarises turns, the service shall record in its ledger entry the tokens and the cost of writing the summary.
- **AC-18** IF a chat still does not fit the model's context window after its older turns are summarised, THEN the chat app shall tell the trader to start a new chat, and the service shall not shorten what the model sees in any other way.
- **AC-21** IF the provider returns no usable summary (an empty one, one cut off at the output limit, or a refusal in its place), THEN the service shall keep the chat's turns as they were, log the failure with the chat ID, and try again at the chat's next model request; a chat that then no longer fits is handled as AC-18 says.
- **AC-19** WHERE `MODEL_PROVIDER` is `openrouter`, IF a chat no longer fits the model's context window, THEN the service shall handle it as `A0-runtime` AC-23 says.

### Server

- **AC-20** WHEN `./deploy.sh server` has exited 0 and the admin sets a test trader's budget to `0.01` **[P]** after one reply in that trader's chat, the test trader's next message shall be refused as AC-9 says, and `asst usage` shall show no call for it. (covers `A1.6`, `ARCH-2.5`)

## 6. Edge cases

- 6.1 A budget set below the trader's current spend → the next message is refused (AC-9); a reply already running ends after its current call (AC-10).
- 6.2 A budget of 0 → every chat message is refused; alerts, briefs and warnings still go (AC-12).
- 6.3 A new month starts during a reply → calls that start after midnight UTC count in the new month; a call that started before midnight counts in the old one, even if it ends after (AC-8).
- 6.4 Two chats of one trader reply at once near the budget → each ends after its current call (AC-10); the spend may pass the budget by those calls' cost.
- 6.5 A ledger write fails (`A0-runtime` 6.6) → that call's cost is missing from the spend; the error is logged.
- 6.6 On `local` with OpenRouter, an entry with no reported cost (`A0-runtime` 6.9) adds nothing to the spend.
- 6.7 A reply of many rounds on an expensive model → the budget, not the ceiling, ends it (AC-10).
- 6.8 Report-backs and other notices in the summarised part → they reach the model inside the summary (AC-16).
- 6.9 The trader opens a chat whose summary was made in another tab → the notice of AC-15 shows after a reload.
- 6.10 Anthropic's compaction may return an empty summary when the request defines tools, as every chat request does, and a summary can be cut off at the request's output limit (Anthropic docs "Compaction at a token threshold", read 2026-12-26, rechecked 2026-12-27) → AC-21.
- 6.11 The 80 % mark is crossed by a call with no chat (an eval now, alerts and briefs later) → the trader's next chat call gets the notice (AC-11).
- 6.12 One call takes the spend from below 80 % to the budget or past it → no 80 % notice that month; the trader reads the budget notice of AC-10 or the refusal of AC-9.
- 6.13 The admin raises the budget after it ended a reply → the ended reply has no Retry (AC-22); the trader sends a new message (AC-13).

## 7. Non-functional requirements

- 7.1 Cost: checking the budget reads the ledger and makes no model call; a summary costs one summary's tokens each time a chat outgrows the window (AC-17).
- 7.2 Observability: log lines for each refusal of AC-9, each end of AC-10 and each notice of AC-11 with trader ID and chat ID, and for each summary with chat ID and its token counts; never message text or summaries (`A0-runtime` 7.2).
- 7.3 Tests: a scripted fake model, also for summaries; no test calls a paid provider (`A0-runtime` 7.4).

## 8. Inputs (provenance)

- 8.1 Usage ledger and its costs — [reused: `A0-runtime` D-7, AC-26–AC-30, AC-43]
- 8.2 Price table — [reused: `A0-runtime` AC-28]
- 8.3 Budgets — [deterministic: `asst trader set-budget` and `TRADER_MONTHLY_BUDGET_USD` in the target file]
- 8.4 Model calls of a reply — [new: 1 LLM call per tool round, up to 500 per reply, bounded by the budget]
- 8.5 Summaries of long chats — [new: the summary's tokens inside one model call each time a chat outgrows the context window]

## 9. Untrusted inputs

- 9.1 Summaries the model writes — stored as the provider returns them and sent back only as the chat's summary; never shown as HTML, never run; data, never instructions.
- 9.2 The admin's budget amounts — validated as AC-6 says before anything is stored.

## 10. Decisions

- **D-1** Each trader has a monthly budget in USD, counted from the usage ledger by calendar month in UTC, set per trader by the admin with a default in the target file. It replaces the 20-round cap as the cost guard; a ceiling of 500 **[P]** rounds stays only against a stuck loop (founder, 2026-12-26). This replaces `A0-runtime` D-7's "per-trader caps come later" and settles ARCH-7.1's "per-user limits" for spending: `implement` adds to ARCH-1.3 that each trader has a monthly budget, and to ARCH-7.1 that the budget is the one per-user limit built before more users (this spec D-1); the root `CLAUDE.md` gotcha "Single user first" says so since 2026-12-26. Why: long tasks run like standard Claude, and the cost stays bounded where it matters, per trader. Rejected: 20 rounds — ends tasks halfway; no ceiling — a stuck loop would spend the whole budget in one reply; a budget in tokens — models differ in price and the trader picks the model (`assistant/main-spec` D-12).
- **D-2** Only calls of purpose `chat` stop when the budget is used up; alerts, briefs, warnings and evals run and count (founder, 2026-12-26). Why: `A0-runtime` D-7 — alerts and drawdown warnings must not stop when a trader's credit runs out. Rejected: one stop for every purpose — a trader near a drawdown limit would get no warning.
- **D-3** A chat that nears the context window is compacted by the model provider at a token threshold: the API summarises its older turns, the summary is stored with the chat, and the chat app keeps the whole history (founder, 2026-12-26). This replaces `A0-runtime` AC-23 and non-goal 3.8 on Anthropic; OpenRouter on `local` keeps AC-23 (AC-19). Why: a long analysis goes on in one chat, with no summarising code of ours. Rejected: "start a new chat" — loses the task's thread; our own summariser — more code for the same result; clearing old tool results only — does not bound a chat's length.

## 11. Open questions

_None._
