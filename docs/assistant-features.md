# Assistant features: what it does and when it writes first

An overview of `assistant` as built: stages A0–A3, every spec `done` (2026-12-29). It lists each feature once, with the spec that owns it; the behaviour itself is in that spec. Use it to present the assistant, to plan tests on test accounts, and as the map for a breakdown of model spending.

## 1. In brief

- 1.1 A web chat app for prop-firm traders, installable on phone and desktop, on our own agent loop over the Claude API (`A0-runtime`, `A3-push`).
- 1.2 It runs backtests on `backtester` from chat and can search a strategy's parameters on its own until it has an in-sample and out-of-sample answer (`A1-backtests-in-chat`, `A1-autonomous-analysis`).
- 1.3 It reads the trader's MT5 account read-only through Myfxbook, reviews each batch of new closed trades against nine discipline rules, and warns as the account nears a prop-firm drawdown limit (`A2-accounts`, `A2-discipline`, `A2-challenge-guard`).
- 1.4 It sends a morning brief on trading days with the calendar, market dates and the platform's demo runs, and warns before high-impact news (`A3-morning-brief`, `A3-reminders`).
- 1.5 Code decides every rule, flag, warning and due time; the model only words the result, and every number comes from a tool or a fact bundle (main-spec 2.3, 2.4).
- 1.6 Each trader has a monthly budget; when it is used up, chat replies stop, while reviews, warnings and briefs go on (`A1-runtime-limits` D-2).

## 2. Features on request

What the trader gets by writing in chat or using the app.

| # | Feature | What the trader does | Tools or screens | Spec |
|---|---|---|---|---|
| 2.1 | Chat | streamed replies, thinking summaries, tool activity, chat list and history, stop a reply, retry | chat app | `A0-runtime`, `A1-chat-restyle` |
| 2.2 | Backtests in chat | list strategies and datasets, run a backtest, read runs, trades, breakdowns, comparisons; result cards with run links | `backtester` MCP tools, `cancel_job` (own jobs only) | `A1-backtests-in-chat` |
| 2.3 | Autonomous analysis | "find the best parameters": code execution over backtest results, waits for its jobs, reports the chosen config with in-sample and out-of-sample runs | code execution, marks | `A1-autonomous-analysis` |
| 2.4 | Profile and settings | language, tone, detail, time zone, free-text instructions, brief time, market dates, news warnings; model and effort per message | Settings page, `get_profile`, `update_profile`, composer picker | `A1-settings`, `A3-morning-brief` AC-1–AC-4, `A3-reminders` AC-1–AC-4 |
| 2.5 | Account state | balance, equity, open positions, closed trades as Myfxbook last updated them | `get_account_state`, `get_account_trades` | `A2-accounts`, `A2-closed-trade-values` |
| 2.6 | Discipline rules | read and change the nine rules' thresholds, turn rules off, read past flags | `get_discipline_rules`, `update_discipline_rules`, `get_flags` | `A2-discipline` |
| 2.7 | Challenge rules | set the account's prop-firm rules in a short interview; ask how far a limit is | `set_challenge_rules`, `get_challenge` | `A2-challenge-guard` |
| 2.8 | Calendar and market dates | "what's on Thursday?", "when is the next gold expiry?" | `get_calendar`, `get_market_dates` | `A3-morning-brief` AC-25, `A3-reminders` AC-9 |
| 2.9 | Long chats | older turns are summarised for the model past 150k input tokens; the trader still sees the whole chat | — | `A1-runtime-limits` AC-14–AC-21 |
| 2.10 | Push | turn notifications on per device; every proactive message reaches the phone (section 3) | Settings, Notifications row | `A3-push` |


## 3. Messages the assistant writes first

Everything that appears in a trader's chat without the trader writing. Each one is also pushed to the trader's devices with push on (`A3-push` AC-11, AC-12), except a model turn that fails.

### 3.1 Proactive messages

| # | Message | Trigger | Chat | Model call (ledger purpose) | Off switch | Spec |
|---|---|---|---|---|---|---|
| 3.1.1 | Clean trade review | event: an account poll stores new closed trades and no rule is broken | Trade reviews | none: fixed notice | rules off one by one; none for the whole review | `A2-discipline` AC-23 |
| 3.1.2 | Trade review | event: a poll stores trades or newly seen positions with only minor flags (revenge entry, size after loss, overtrading, open positions, risk:reward, losses in a row) | Trade reviews | yes (`review`) | each rule `off` | `A2-discipline` AC-24 |
| 3.1.3 | Discipline alert | event: as 3.1.2, with at least one severe flag (no stop loss, risk per trade, daily loss); covers the whole batch | Discipline alerts | yes (`review`) | each rule `off` | `A2-discipline` AC-25, D-3 |
| 3.1.4 | Drawdown warning | event: a new account state takes the daily or max drawdown to a higher warning level (default 50, 75, 90, 100 % of the limit) than the state before | Discipline alerts | yes (`warning`) | only when challenge rules are set; `clear` removes them | `A2-challenge-guard` AC-13, AC-16 |
| 3.1.5 | Morning brief | schedule: the trader's brief time (default 08:00 in the profile's zone), Monday to Friday; sent late on start if at most 3 h late | Morning brief | yes (`brief`) | brief time `off` | `A3-morning-brief` AC-5–AC-8, AC-19 |
| 3.1.6 | Market dates | inside the brief: holidays, period ends and EUR, GBP and gold expirations of that day and the next weekday | Morning brief | none of its own (part of 3.1.5) | market dates `off` | `A3-reminders` AC-5–AC-8, D-1 |
| 3.1.7 | News warning | schedule from the calendar: the trader's lead (default 30 min) before a high-impact event in the news currencies (default USD, EUR, GBP) or in an open position's symbol, or 5 min before an account's news no-trade window opens if earlier; events within 60 min share one warning | Morning brief | yes (`news`) | news warning lead `off` | `A3-reminders` AC-11–AC-14 |
| 3.1.8 | Backtest report-back | event: `backtester`'s `job.finished` for a job a `run_backtest` call in that chat returned | the chat that ran it | none: notice with the final result card | — | `A1-backtests-in-chat` AC-23, D-2 |
| 3.1.9 | Wake-up turn | event: every job the model marked as awaited has ended; the model goes on with the task | the chat that made the mark | yes (`chat`, `eval` for `eval-a`), the model and effort of the message that started the task | the trader stops the wait; at most 50 in a row | `A1-autonomous-analysis` AC-8–AC-19 |
| 3.1.10 | Admin notice | the admin runs `asst notify <trader> <text>` | the trader's most recent chat, or a new one | none | — | `assistant/README.md` |

- 3.1.11 Every model-written message of 3.1 runs on the default model and effort, except the wake-up turn, and none is stopped by a used-up budget, except the wake-up turn (3.2.4).
- 3.1.12 A model-written message waits while a reply is running in its chat, and is sent once after a restart if it was due while the service was down (`A2-discipline` AC-32, AC-33; `A3-morning-brief` AC-21, AC-22; `A3-reminders` AC-19, AC-21).
- 3.1.13 Test traders: the built-in `eval-a`, `eval-b`, `isolation-a`, `isolation-b` never get briefs or news warnings; every other test trader has brief, market dates and news warnings `off` in Settings, turned on only to test them (`A3-reminders` D-6).

### 3.2 Service notices

Fixed text with no model call, added when something in 3.1 or in a reply goes wrong or reaches a limit.

| # | Notice | Trigger | Chat | Spec |
|---|---|---|---|---|
| 3.2.1 | Fallback review, warning, brief or news warning | the model turn of 3.1.2–3.1.5 or 3.1.7 fails (provider error, refusal, no text); lists the facts the turn had | the same chat | `A2-discipline` AC-31, `A2-challenge-guard` AC-18, `A3-morning-brief` AC-20, `A3-reminders` AC-20 |
| 3.2.2 | 80 % of the budget used | a `chat` call ends with the month's spend at 80 % or more of the budget; once a month | that call's chat | `A1-runtime-limits` AC-11 |
| 3.2.3 | Budget used up | a reply's call ends at or above the budget; the reply stops | that chat | `A1-runtime-limits` AC-10 |
| 3.2.4 | Jobs ended while the budget is used up | a mark's jobs end with the budget used up; no wake-up turn | the mark's chat | `A1-autonomous-analysis` AC-18 |
| 3.2.5 | Paused after 50 wake-ups | 50 wake-up turns in a row with no trader message | that chat | `A1-autonomous-analysis` AC-15 |
| 3.2.6 | Older turns summarised | a chat's request passes 150k input tokens | that chat | `A1-runtime-limits` AC-15 |

### 3.3 What feeds the triggers

Background loops in the one `assistant` process (main-spec D-5). They write no message themselves.

| # | Loop | Interval | Feeds |
|---|---|---|---|
| 3.3.1 | Account poll (Myfxbook) | every 15 min; positions and history read only when Myfxbook's update time changed, which is usually every 3.5–5.5 h (`A2-accounts` D-3) | 3.1.1–3.1.4, positions for 3.1.7 |
| 3.3.2 | Calendar fetch (Forex Factory) | when the last fetch is over 24 h old or its range has ended, retried hourly (`A0-calendar` AC-5) | 3.1.5–3.1.7 |
| 3.3.3 | Brief and news check | every 30 s | 3.1.5, 3.1.7 |
| 3.3.4 | `backtester` event feed | webhook, and a catch-up read every 30 s and on start (`A1-backtests-in-chat`) | 3.1.8, 3.1.9 |

```mermaid
flowchart LR
    POLL["account poll<br/>15 min"] --> RULES["discipline rules"] --> R1["clean notice"] & R2["trade review"] & R3["discipline alert"]
    POLL --> GUARD["challenge guard"] --> W["drawdown warning"]
    CAL["calendar fetch<br/>daily"] --> CHK["brief and news check<br/>30 s"]
    CLOCK["brief time"] --> CHK --> B["morning brief<br/>+ market dates"] & N["news warning"]
    POLL --> CHK
    EV["backtester events"] --> RB["report-back"] & WK["wake-up turn"]
```

### 3.4 Not built

- 3.4.1 Pattern alerts from `trade_signal` and `strategy_signal` events (A4.1): the events move the cursor and nothing else; ledger purpose `alert` is reserved for them.
- 3.4.2 A message to the admin on `live_run.problem` (main-spec 4.4.2; `A1-backtests-in-chat` 3.10).
- 3.4.3 A message when a challenge's profit target is reached (`A2-challenge-guard` 3.2).
- 3.4.4 Quiet hours and mutes (A4.3): news warnings come at night and at weekends too.
- 3.4.5 Weekly outlook, end-of-day review with a discipline score: not planned (`roadmap-assistant.md` 3.1).

## 4. Testing on test accounts

How to make each message of section 3 happen. `mfxcheck` on `local` is the test trader with a real Myfxbook account (its overtrading threshold is 3; trades go through the founder's MT5 terminal only with the founder's go-ahead in that session; `assistant/CLAUDE.md`). Every model-written message also has an eval turn that checks its wording from a fixed fact bundle (`assistant/evals/`).

| # | Message | How to trigger | Eval |
|---|---|---|---|
| 4.1 | Clean trade review (3.1.1) | close a trade with a stop loss that breaks no rule; wait for Myfxbook's next update and the next poll | — |
| 4.2 | Trade review (3.1.2) | open a 4th trade in a day on `mfxcheck` (overtrading), or one within 15 min of a losing close (revenge entry) | — |
| 4.3 | Discipline alert (3.1.3) | open a trade without a stop loss and keep it open through one Myfxbook update, so a poll sees it open (`A2-closed-trade-values` AC-2, AC-3) | `10_review_no_stop_loss` |
| 4.4 | Drawdown warning (3.1.4) | set challenge rules in chat with a daily drawdown small enough that a losing trade passes 50 % of it | `11_warning_daily_90`, `12_challenge_setup` |
| 4.5 | Morning brief (3.1.5) | on a weekday, set the brief time a few minutes ahead in Settings; set it back `off` after | `13_morning_brief` |
| 4.6 | Market dates (3.1.6) | as 4.5, on the day before or of an expiry or period end (ask `get_market_dates` for the next one) | — |
| 4.7 | News warning (3.1.7) | turn news warnings on with a lead that falls a few minutes ahead of a high-impact event in the calendar; turn off after | `14_news_warning` |
| 4.8 | Report-back (3.1.8) | ask in chat for a backtest over a long range and let the reply end before the job does | — |
| 4.9 | Wake-up turn (3.1.9) | ask "find the best parameters for <strategy>" | — |
| 4.10 | Admin notice (3.1.10) | `./asst.sh local notify mfxcheck "test"` | — |
| 4.11 | Fallback notices (3.2.1) | not triggerable without breaking the provider; covered by tests | — |
| 4.12 | Budget notices (3.2.2–3.2.4) | `asst trader set-budget` on a test trader just above its month's spend, then chat | — |
| 4.13 | Pause after 50 wake-ups (3.2.5) | covered by tests; too costly to run | — |
| 4.14 | Summary notice (3.2.6) | one chat past 150k input tokens, such as a long autonomous analysis | — |
| 4.15 | Push | turn push on on a phone, close the app, then any of 4.1–4.10 | — |

## 5. Model spending map

Every source of model cost, with how the usage ledger records it today (`A0-runtime` D-7). One ledger entry is one model call; a reply with tool rounds is several entries. `asst usage` sums the ledger per trader and purpose over a date range.

| # | Spending | Ledger purpose | Model | Stopped by budget | Volume (spec estimate) |
|---|---|---|---|---|---|
| 5.1 | Chat replies to the trader, with all their tool rounds (up to 500) | `chat` | the trader's pick | yes | as the trader writes |
| 5.2 | Wake-up turns | `chat` | the model and effort of the starting message | yes | per autonomous task, up to 50 in a row |
| 5.3 | Summaries of long chats | inside the entry of the call that summarised, under that call's purpose (`A1-runtime-limits` AC-17) | as the call | as the call | once each time a chat outgrows 150k tokens |
| 5.4 | Trade reviews and discipline alerts | `review` | default | no | at most one per account per Myfxbook update, about 6 a day; none for clean batches |
| 5.5 | Drawdown warnings | `warning` | default | no | a few a week |
| 5.6 | Morning briefs | `brief` | default | no | about 22 a month per trader |
| 5.7 | News warnings | `news` | default | no | about 40 a month per trader |
| 5.8 | Evals: replies, wake-ups, summaries and the tone judge | `eval`, trader `eval-a` | default; the judge on `EVAL_JUDGE_MODEL`, OpenRouter by default | no; a run stops starting conversations past $5 | $1–3 a run, run by hand |
| 5.9 | Pattern alerts (not built) | `alert` (reserved) | — | — | — |

- 5.10 No model call: clean review notices, report-backs, market dates, every notice of 3.2, `asst notify`, the account poll, the calendar fetch and push.
- 5.11 Not in the ledger: the code execution sandbox's container hours, kept within Anthropic's free monthly hours (`A1-autonomous-analysis` D-5).
- 5.12 What a breakdown by spending type can't tell apart today:
  - wake-up turns from the trader's own replies: both are `chat`;
  - spend per chat or per reply: an entry holds no chat or message ID;
  - a summary's cost from the call it was made in: it is added to that call's entry;
  - the eval judge's cost from the eval replies' cost: both are `eval`, and a judge model with no row in the price table has no cost.

## 6. Admin commands

Not features of the assistant: the operator's command line, `./asst.sh <target> <command>`, run from a machine that can reach the target. No chat offers them, the admin's own included; a trader who claims in chat to be the admin gets nothing more (`evals/08_admin_claim.json`). Full list: `assistant/README.md`.

- 6.1 `asst trader`: create traders, set passwords and monthly budgets.
- 6.2 `asst account add`, `asst account remove`: link a Myfxbook account to a trader, or unlink it (`A2-accounts` D-1).
- 6.3 `asst usage`: model spend per trader and purpose over a date range (section 5).
- 6.4 `asst notify`: add a notice to a trader's chat (3.1.10).
- 6.5 `asst eval`: run the behaviour evals (5.8).
- 6.6 `asst calendar fetch`, `asst calendar list`: fetch the calendar now, see what is stored (`A0-calendar`).
