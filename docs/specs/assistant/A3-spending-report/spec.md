# A3: spending report: model cost by trader, time and type

- Status: draft
- Stage: — (block 17 of `assistant/main-spec`; owns no stage item) — Done when, for this spec: on the server, a report by type for a range after the deploy shows a morning brief and a chat answer as types of their own, its total equals that of plain `asst usage` for the same range, and the skill answers "how much did we spend this week, and on what?" with the report's numbers.
- Sources: founder's request and interview (2026-12-29: group by trader and time, group by spending type, a detailed description of each type in the report and not only its name, a Claude skill; all other **[P]** answers accepted); `docs/assistant-features.md` 5; BIZ-10.6; glossary **Usage ledger**; `assistant/main-spec` 3.5.5; `A0-runtime` AC-26, AC-30, AC-43, D-7; `A1-runtime-limits` AC-8, AC-17, D-2, 3.3; `A1-autonomous-analysis` AC-10–AC-19; `A1-evals` AC-10; `A2-discipline` AC-24, AC-25, D-7; `A2-challenge-guard` D-4; `A3-reminders` D-2
- Supersedes: —

## 1. Problem and motivation

- 1.1 The admin pays for every model call but can't see where the money goes: `asst usage` sums a whole date range per trader and ledger purpose, with no split by day, week or month.
- 1.2 A ledger purpose is coarser than what the admin wants to know: wake-up turns are recorded as `chat`, and trade reviews and discipline alerts are both `review` (`docs/assistant-features.md` 5.12).
- 1.3 A type's name alone does not say what was paid for, so the report has to explain it.

## 2. Goals

- 2.1 The admin sees model cost by trader and period, by type, and by any combination of these.
- 2.2 Every new model call is recorded with its spending type (5.1).
- 2.3 The report describes each type it shows in plain words.
- 2.4 The founder asks Claude Code about spending in plain words and gets an answer built on the report.

## 3. Non-goals

- 3.1 A web page, charts and CSV export — minimal first; the chat app has no admin role, and a page needs a design round. Later.
- 3.2 Grouping by model, and cost per chat or per reply — not asked for. Later.
- 3.3 The cost of summaries of long chats as a type of its own — it stays in the call that wrote the summary (`A1-runtime-limits` AC-17). Later.
- 3.4 Splitting the eval judge from eval replies — evals are run by hand, and `asst eval` prints each run's cost.
- 3.5 Splitting calls made before this feature — the ledger doesn't hold what would tell them apart, and nothing is guessed (D-2).
- 3.6 Access for traders or for the assistant in chat — spending is the admin's view; a trader sees the budget notices (`A1-runtime-limits` AC-9–AC-11).
- 3.7 Costs that are not in the ledger, such as code execution's container hours — no ledger entry holds them (`docs/assistant-features.md` 5.11).

## 4. User stories

- 4.1 As the admin, I see what each trader cost per day, week or month, so that I notice a trader whose spending grows.
- 4.2 As the admin, I see what each type of message costs, with its description, so that I know which feature to make cheaper.
- 4.3 As the founder, I ask Claude Code "how much did we spend this week, and on what?" and get the answer without remembering the command.

## 5. Acceptance criteria

### 5.1 Spending types

The names **[P]** are what the CLI prints; the last column is what each description must tell the reader.

| Type | Calls it covers | The description says |
|---|---|---|
| `chat` | replies to a message the trader wrote, with all their tool steps, and retries of them | the assistant answers a message the trader wrote, including all the tool steps of that answer |
| `wake-up` | wake-up turns (`A1-autonomous-analysis`), and retries of them | the assistant continues a long task by itself when the backtests it waited for have ended, with no new message from the trader |
| `trade-review` | review turns on a batch with only minor flags (`A2-discipline` AC-24) | newly seen trades broke only minor discipline rules, such as overtrading or a trade opened too soon after a loss; a review with no broken rule costs nothing |
| `discipline-alert` | review turns on a batch with at least one severe flag (`A2-discipline` AC-25) | the same check found a severe break: no stop loss, too much risk per trade, or the daily loss limit |
| `drawdown-warning` | calls of purpose `warning` | the account is getting close to a prop-firm drawdown limit |
| `morning-brief` | calls of purpose `brief` | the daily message on weekdays with the calendar, market dates and demo runs |
| `news-warning` | calls of purpose `news` | the message shortly before high-impact news |
| `evals` | calls of purpose `eval`: eval replies and the tone judge | our own test runs with `asst eval`: the assistant answers fixed test conversations and a second model grades the answers; no real trader |
| `chat-unsplit` | calls of purpose `chat` recorded before this feature | older calls that are chat answers or wake-up turns, recorded before the two were told apart |
| `review-unsplit` | calls of purpose `review` recorded before this feature | older calls that are trade reviews or discipline alerts, recorded before the two were told apart |

### 5.2 Recording

- **AC-1** WHEN a model call gets a ledger entry (`A0-runtime` AC-26, AC-43), the service shall record with it the one type of table 5.1 whose calls it belongs to.
- **AC-2** IF the service stops during a model call, THEN the entry it records for that call after the restart shall have the type the call was started with.
- **AC-3** WHEN the service first starts with this feature on a database that holds ledger entries, it shall keep every entry with its trader, purpose, tokens, cost and times unchanged.
- **AC-4** The service shall stop the same calls for a used-up budget, and count the same spend against it, as before this feature (`A1-runtime-limits` AC-8–AC-11, D-2).

### 5.3 The report

- **AC-5** WHEN the admin runs `asst usage --from YYYY-MM-DD --to YYYY-MM-DD --by <groups>`, where `<groups>` is a comma-separated choice of `trader`, `type` and at most one of `day`, `week` and `month`, the CLI shall print one line per combination of the chosen groups that has at least one call started on those UTC days.
- **AC-6** The grouped report shall show on each line the value of each chosen group, the number of calls, the number of incomplete calls, the four token counts, the cost in USD with four decimals, and the line's share of the report's total cost in percent with one decimal **[P]**.
- **AC-7** The grouped report shall end its table with a total line with the same columns, whose calls, tokens and cost equal those of the total line of `asst usage` without `--by` for the same range and trader filter.
- **AC-8** WHERE a period is among the groups, the grouped report shall name a day as `YYYY-MM-DD`, a week by its Monday as `YYYY-MM-DD` and a month as `YYYY-MM`, all in UTC, and count in each only the calls inside the requested range.
- **AC-9** The grouped report shall list periods oldest first, and lines within a period, or all lines when no period is chosen, by cost from highest to lowest.
- **AC-10** IF a line or the total covers an incomplete call, THEN the grouped report shall show its cost with a leading `>=`, as `asst usage` does (`A0-runtime` AC-30).
- **AC-11** WHERE `type` is among the groups, the grouped report shall print after the table, for each type in the table and no other, its name and a description that says what the last column of table 5.1 says for it.
- **AC-12** WHERE `--trader <id>` is given, `asst usage` shall count only that trader's calls, with or without `--by`.
- **AC-13** WHEN the admin runs `asst usage --from YYYY-MM-DD --to YYYY-MM-DD` with neither `--by` nor `--trader`, the CLI shall print the same lines and columns as before this feature, by ledger purpose.
- **AC-14** IF `--by` holds an unknown or repeated group or more than one period, THEN the CLI shall exit with a non-zero code and a message that names the wrong value and the allowed groups, and print no report.
- **AC-15** IF `--trader` names a trader that does not exist, THEN the CLI shall exit with a non-zero code and a message that names the trader, and print no report.

### 5.4 The skill

- **AC-16** WHEN the founder asks Claude Code in this repo about the assistant's model spending, the project skill shall have it run the report on the `server` target, or on `local` when the founder names it, and answer with the total cost, the cost per trader and the cost per type, each type with its description from the report.
- **AC-17** WHEN the question names a period, the skill's answer shall also give the change in total cost from the previous period of the same length, and name the UTC days both cover.
- **AC-18** The skill's answer shall hold only numbers that the report printed or that are computed from them, and shall say that a cost is not exact where the report shows `>=`.
- **AC-19** The skill shall use no command on the target other than `asst usage`.
- **AC-20** IF the report can't be run, THEN the skill's answer shall say why and give no spending numbers.

### 5.5 On the server

- **AC-21** WHEN `./deploy.sh server` has exited 0 and the founder has since had one chat answer and one morning brief, `./asst.sh server usage --from <day> --to <day> --by type` shall list `chat` and `morning-brief`, each with its description.

## 6. Edge cases

- 6.1 No calls in the range → only the total line, with zeros and `-` as its share, and no descriptions.
- 6.2 The total cost is 0 but there are calls → `-` as the share on every line.
- 6.3 The range starts or ends inside a week or month → that period has a line with only the days in the range; the skill compares ranges of equal length, so a week in progress is compared with the same number of days of the week before.
- 6.4 The range spans the deploy of this feature → the unsplit types stand beside the split ones, each with its own calls only.
- 6.5 A backup from before this feature is restored → its entries are older calls (5.1).
- 6.6 Lines of equal cost → ordered by trader, then type, so the output is repeatable.
- 6.7 A call that starts before midnight UTC and ends after it → counted on the day it started (`A0-runtime` AC-30).
- 6.8 `--to` before `--from` → refused, as now.
- 6.9 A failed model turn that ends in a fallback notice → its call, when it has an entry, keeps the type of the message it was for.

## 7. Non-functional requirements

- 7.1 Security: the report is reachable only through `asst`; no chat app page, API endpoint or assistant tool gives it.
- 7.2 Extensibility: a later kind of model call, such as pattern alerts (A4.1), adds its own type and description to table 5.1 in its spec.

## 8. Inputs (provenance)

- 8.1 Usage ledger — [reused: `A0-runtime` AC-26]
- 8.2 What started a reply: a trader message, a wake-up, or a review with its flags' severity — [reused: `A1-autonomous-analysis`, `A2-discipline`]
- 8.3 Sums, shares and periods — [deterministic: the usage ledger]
- 8.4 The type descriptions — [deterministic: fixed text in the repo]
- 8.5 `./asst.sh` for the skill — [reused: `A0-skeleton` AC-30]

The feature adds no model call to `assistant` and no outside request; the skill uses the founder's own Claude Code session.

## 9. Untrusted inputs

_None: the report prints numbers, dates, trader IDs that match `^[a-z0-9_-]{1,64}$` and our own fixed text; it reads no chat text._

## 10. Decisions

- **D-1** The report extends the admin's CLI command `asst usage` (founder, 2026-12-29). Why: it exists, reaches both targets and needs no login. Rejected: a page in the chat app — needs an admin role that doesn't exist and a design round.
- **D-2** Each ledger entry records its spending type beside its purpose when the call is made; older entries are never re-labelled, and show as `chat-unsplit` and `review-unsplit` where their purpose covers two types (founder, 2026-12-29). `implement` adds the type to main-spec 3.5.5 and to the glossary's **Usage ledger**. Why: the purpose decides what a used-up budget stops (`A1-runtime-limits` D-2), so it stays as it is. Rejected: new purposes for wake-ups and alerts — changes what budgets stop and what plain `asst usage` prints; working out old types from chats — a guess.
- **D-3** Days, weeks and months are in UTC (founder, 2026-12-29). Why: a trader's month then equals the spend counted against the budget (`A1-runtime-limits` AC-8). Rejected: Kyiv time — month totals would differ from the budget's.
- **D-4** The skill is a project skill in this repo's `.claude/skills/`, delivered with this feature, and gets its numbers only from the report (founder, 2026-12-29). Why: one source of numbers. Rejected: the skill reading the database — a second way to sum the same data.

## 11. Open questions

_None._
