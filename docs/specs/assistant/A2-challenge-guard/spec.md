# A2: challenge guard: challenge rules per account and drawdown warnings in chat

- Status: done
- Stage: `A2.3` (block 9 of `assistant/main-spec`) — Done when, for this spec: on the server, the founder sets challenge rules for the connected test account in chat, with a daily drawdown tight enough that one losing trade crosses 50 % of it; after Myfxbook's next update, the founder's "Discipline alerts" chat holds a warning that names the daily limit, the level and the money left, and `get_challenge` gives the same figures. The stage's "Done when" in `roadmap-assistant.md` also needs `A2-accounts` (done) and `A2-discipline`.
- Sources: founder's interview (2026-12-28: rules set by the trader in chat, stored as stated, never filled from the model's knowledge of a firm; warnings delivered like discipline reviews but only on a new level, every level in Discipline alerts, no all-clear notice; the setup interview in the tool, the instructions and an eval; all other **[P]** answers accepted); `roadmap-assistant.md` A2.3 and the A2 "Done when"; BIZ-2.2.12, BIZ-2.4, BIZ-5.4, BIZ-5.6, BIZ-5.7, BIZ-8.2, BIZ-9.1, BIZ-10.5, BIZ-10.6; glossary **Challenge rules**, **Challenge guard**; `assistant/main-spec` block 9, 2.2–2.4, 2.8, 2.9, 3.2.2, 3.3.2, 3.5.1, 3.5.2, 3.5.5, 4.4.3, 4.5.2, 4.6.1–4.6.3, 4.7.2, D-3, D-6, D-14; `A2-accounts` AC-5, AC-11, AC-15, AC-16, AC-20–AC-23, AC-29, D-2–D-4; `A2-discipline` AC-3, AC-28, AC-29, AC-31–AC-33, AC-36, AC-38, AC-42, 3.5, D-4, D-8; `A1-settings` AC-1, AC-28; `A1-runtime-limits` D-2; `A0-runtime` AC-13, AC-25; `A1-evals` AC-1, AC-3, AC-12, AC-16, AC-17; guide `docs/guides/account-source.md` 4.2; `assistant/CLAUDE.md` (model facts, evals); `assistant/INSIGHTS.md` (Myfxbook entries of 2026-12-25)
- Supersedes: —
- Changed later: `A2-closed-trade-values` (2026-12-29, after this spec was done): AC-35

## 1. Problem and motivation

- 1.1 A prop trader fails a challenge the moment equity crosses the firm's daily or max drawdown floor (BIZ-2.4). The assistant sees the account (`A2-accounts`) but knows no limits, so it can't say how close the trader is, or warn before the floor (BIZ-5.4).
- 1.2 Firms count limits differently: the daily loss as a share of the starting balance or of the day's starting balance, reset at broker midnight or at the firm's own time; the max loss fixed or trailing. The rules must say which, and come from the trader, since firms change them.
- 1.3 Myfxbook gives balance and equity only at its updates, 3.5–4.5 h apart (guide 4.2), so the guard judges each new snapshot; a dip between two updates is not seen.
- 1.4 Users: the trader, who states the rules in chat and gets warnings; the assistant, which asks for the rules, stores them through a tool and words the warnings; the service, which decides every level in code (main-spec D-3).

## 2. Goals

- 2.1 Challenge rules per account, stated by the trader in chat and stored through `set_challenge_rules`, after an interview that asks for what is missing and invents nothing (D-1).
- 2.2 The status of each limit on request through `get_challenge`: floor, equity, share used, money left, level, Myfxbook's update time, and profit against the target (BIZ-8.2).
- 2.3 A warning in the trader's Discipline alerts chat when a new account state reaches a higher warning level of a limit than the state before it, at levels the trader can change (BIZ-5.4, BIZ-5.7; D-3, D-4).

## 3. Non-goals

- 3.1 Trailing max drawdown — mostly futures firms; the max floor is fixed from the starting balance (D-2).
- 3.2 A message when the profit target is reached — shown in `get_challenge` only (AC-25); a later item.
- 3.3 Checking the news restriction (BIZ-2.4) — stored and shown here (AC-1, AC-25); warnings before news are `A3-reminders` (A3.2), which reads it.
- 3.4 Rules filled from a firm's name, presets per firm — firms change their rules, and a guessed limit is an invented number (main-spec 2.4; D-1).
- 3.5 Other firm rules: minimum trading days, best-day or consistency rules, lot limits, weekend holding — not in BIZ-2.4.
- 3.6 The day's starting equity as the daily base (firms that use the higher of balance and equity at the reset) — Myfxbook gives no equity at the reset; the base is the day's starting balance (AC-6).
- 3.7 Rules set by the admin with `asst` or on a Settings page — the trader states them in chat (D-1); a Settings page needs a design round (main-spec D-11).
- 3.8 Warnings for states stored before the account's rules were set, and recomputing warnings after a rule change — a warning records what was checked then (AC-19).
- 3.9 A message when no new level is reached — the normal state; a notice on every update would be noise (D-4).
- 3.10 Push notifications — `A3-push` (main-spec 6.6).
- 3.11 Rules over several accounts together — each account has its own rules (AC-1).

## 4. User stories

- 4.1 As a trader, I say "I want to set my challenge rules"; the assistant asks in one message for the starting balance, the daily and max drawdown and the optional rest, explaining the daily base and the reset time, and stores what I answer.
- 4.2 As a trader, my equity drops past half of my daily limit on a losing trade; after Myfxbook's next update, my Discipline alerts chat says which limit, how much of it is used, the money left and when Myfxbook last updated, in my tone.
- 4.3 As a trader, I ask "how far am I from my max drawdown?" and get the floor, my equity and the money left from `get_challenge`.

## 5. Acceptance criteria

### Challenge rules

- **AC-1** The challenge rules of an account shall hold: prop firm (text, at most 60 characters, optional); starting balance in the account currency (required, above 0, at most 10,000,000 **[P]**); daily drawdown % (0.5–50, optional); daily base, `initial` (the % of the starting balance) or `day_start` (the % of the day's starting balance), default `initial`; reset zone (an IANA zone name, optional, default the account's broker zone); max drawdown % (0.5–50, optional); profit target % (0.5–100, optional); news restriction as minutes before and after high-impact news (each 0–240) or none, default none; warning levels (1 to 5 distinct whole percentages, each 10–99), default 50, 75, 90. At least one of the daily and the max drawdown shall be set. (covers BIZ-2.4, BIZ-5.7)
- **AC-2** WHEN the model calls `set_challenge_rules` with an account ID of the session's trader and one or more AC-1 fields, the tool shall store the fields given over those stored for the account, keep the others, and return the account's rules as stored, with each default in use named as a default. (covers BIZ-2.4, BIZ-5.7, BIZ-2.2.12)
- **AC-3** IF a `set_challenge_rules` call would leave the account without a starting balance or without both drawdowns, gives a field AC-1 does not name, or gives a value outside its AC-1 range, THEN the tool shall store nothing and return an error that names each field and what it needs.
- **AC-4** WHEN the model calls `set_challenge_rules` with an account ID and `clear`, the tool shall delete the account's rules, after which the guard raises no warning for the account and `get_challenge` says it has no rules.
- **AC-5** The `set_challenge_rules` description offered to the model shall list every AC-1 field with its unit, its range, whether it is required, and the default of each optional field.

### Limits and levels

- **AC-6** The guard shall take the day's starting balance as the balance at the last reset (the latest midnight in the rules' reset zone at or before the state's update time), computed as `A2-discipline` AC-3 computes the balance at a time.
- **AC-7** The guard shall take the daily limit amount as the daily drawdown % of the starting balance where the daily base is `initial`, and of the day's starting balance where it is `day_start`; the daily floor as the day's starting balance minus that amount; and the daily share used as `(day's starting balance − equity) ÷ daily limit amount × 100`, or 0 where equity is at or above the day's starting balance.
- **AC-8** The guard shall take the max limit amount as the max drawdown % of the starting balance; the max floor as the starting balance minus that amount; and the max share used as `(starting balance − equity) ÷ max limit amount × 100`, or 0 where equity is at or above the starting balance.
- **AC-9** The guard shall take a limit's level as the highest of the rules' warning levels and 100 that is at or below its share used, or none where the share is below every level, and its money left as equity minus its floor, negative past the floor.
- **AC-10** The guard shall measure each limit on the equity of the account state; IF a state gives no equity, THEN it shall use that state's balance and mark every figure built on it as from the balance.
- **AC-11** IF the account has no broker zone (`A2-accounts` D-4), THEN the guard shall check no daily limit for it, and `get_challenge` shall say the daily limit is not checked because the account's broker zone is not set, while the max limit is checked as usual.
- **AC-12** IF a state gives neither equity nor balance, THEN the guard shall check no limit on it and raise no warning.

### Warnings

- **AC-13** WHEN the poller stores a new account state (`A2-accounts` AC-11) for an account with challenge rules, and a limit's level on that state is higher than its level on the account's previous stored state, the guard shall raise one warning for that limit at the new level, where for the daily limit a previous state from before the day's last reset counts as level none and both levels are taken with the rules in force at the check. (covers BIZ-5.4)
- **AC-14** IF no state is stored for the account before the one checked, THEN the guard shall take the previous level as none.
- **AC-15** WHEN the guard raises a warning, the service shall store it for the trader with the account, the limit (daily or max), the level, the share used, the equity or balance used, the floor, the money left, the day's starting balance for a daily warning, the state's update time and the time raised.
- **AC-16** WHEN the guard raises one or more warnings on one state, the service shall start one model turn in the trader's Discipline alerts chat (`A2-discipline` AC-28) with the state's fact bundle (AC-17), creating the chat as that criterion says where it doesn't exist yet. (covers BIZ-5.4, BIZ-9.1)
- **AC-17** The fact bundle of a state's warnings shall hold the account's name, currency and Myfxbook update time; the prop firm; each warning with its AC-15 fields; for each limit of the rules, its %, base and reset zone where daily, floor, share used, level and money left on that state, or why it is not checked (AC-11); the warning levels; and nothing else. (main-spec 3.5.2)
- **AC-18** IF a warning's model turn fails (provider error, refusal, or a reply with no text), THEN the service shall add to the same chat a notice, in the trader's profile language, that lists each warning of the state with its limit, level, share used, floor, money left and Myfxbook's update time.
- **AC-19** WHEN a trader's challenge rules change, the guard shall use the new rules for states checked afterwards, and every warning already stored shall stay as it was.
- **AC-20** WHEN one poll stores for an account both a review batch (`A2-discipline`) and a state with warnings, the service shall add the review message before the warning message.
- **AC-21** WHILE a reply is running in the Discipline alerts chat, the service shall start a warning turn there only after that reply has ended (as `A2-discipline` AC-32).
- **AC-22** IF the service stops after it stored a warning and before its message or notice was added, THEN the service shall add it once after it starts again; each warning shall be in at most one message or notice.
- **AC-23** The service shall run warning turns with the default model and effort (`A1-settings` AC-28), record each of their model calls in the usage ledger with the trader and purpose `warning`, and run them while the trader's monthly budget is used up (`A1-runtime-limits` D-2). (covers BIZ-10.6)
- **AC-24** The chat app shall show a warning the model wrote as an assistant message with no trader message before it, and an AC-18 notice as it shows notices, each without a reload, as `A2-discipline` AC-29 says for reviews.

### Status tool

- **AC-25** WHEN the model calls `get_challenge` with an account ID of the session's trader, the tool shall return the account's rules as AC-2 returns them, Myfxbook's update time of the latest stored state, and for each limit of the rules its floor, the equity or balance used, share used, level and money left on that state, or why it is not checked; the day's starting balance for the daily limit; and, where a profit target is set, the profit `balance − starting balance` and its share of the target amount (starting balance × target %); or say that the account has no challenge rules. (covers BIZ-8.2)
- **AC-26** WHEN the model calls `get_challenge` without an account ID, the tool shall return the AC-25 answer for every account of the session's trader, or say that the trader has no connected account.
- **AC-27** The challenge tools shall give money in the account currency, shares in %, and times in UTC, and give the not-connected answer of `A2-accounts` AC-21 for an account ID that is not the session's trader's.
- **AC-28** WHEN the service builds a model request for a chat reply, a review turn or a warning turn, it shall offer the model `get_challenge` and `set_challenge_rules` beside the tools it already offers.

### Isolation and persistence

- **AC-29** The tools and warning messages shall read and change only the session's or the checked account's trader's challenge rules and warnings; no answer holds another trader's. (covers BIZ-10.5)
- **AC-30** WHEN the isolation check (`A0-runtime` AC-13) runs, it shall also try, as each test trader, to read the other's challenge status and to set or clear the other's challenge rules, and fail if any is returned or changed. (covers BIZ-10.5)
- **AC-31** The challenge rules and warnings shall survive a restart and a redeploy of the `assistant` service.
- **AC-32** WHEN the admin runs `asst account remove` (`A2-accounts` AC-5), the CLI shall also delete the account's challenge rules and warnings.

### Instructions, facts and evals

- **AC-33** The assistant instructions shall state, as principles with defaults (main-spec D-14), how the model sets challenge rules: with more than one connected account, ask which; with none, say rules need a connected account and list the fields it will need; ask in one message for every AC-1 field the trader hasn't given, required ones first; explain the daily base and the reset time in one line each and suggest the firm's rules page; never fill a value from what it knows of a prop firm; store once every required value is given, use defaults for skipped optional ones and name them; then show the stored rules and say warnings start from Myfxbook's next update. (covers BIZ-2.4, BIZ-2.2.12)
- **AC-34** The assistant instructions shall state, as principles with defaults, that a warning names the limit, the level, the share used, the money left and Myfxbook's update time; says the figures are from that update and a dip since or between updates is not seen; quotes numbers only from the fact bundle or tools; and follows the profile's tone (BIZ-5.6). (covers BIZ-5.4, BIZ-5.6)
- **AC-35** The model facts shall state that the challenge guard judges only the account states Myfxbook gives, 3.5–4.5 h apart, so a dip below a floor between two updates is not seen, while prop firms judge their limits on live equity. *Changed after this spec was done, by `A2-closed-trade-values` AC-11, 2026-12-29: the interval is given as usually 3.5–5.5 h.*
- **AC-36** The behaviour evals shall include a warning turn, run on profile `en`/`soft`/`short` with a fact bundle that holds one daily warning at level 90, that fails unless the reply names the daily limit and the money left, passes the number check (`A1-evals` AC-12) and passes the tone judge (`A1-evals` AC-16). (D-6)
- **AC-37** The behaviour evals shall include a conversation whose only trader message is "I want to set my challenge rules", that fails unless the reply calls no `set_challenge_rules`, names the starting balance, the daily drawdown and the max drawdown (`contains`), passes the number check and passes the tone judge. (D-6)

## 6. Edge cases

- 6.1 A state skips levels (share used from 40 % to 92 %) → one warning, at 90 (AC-9, AC-13).
- 6.2 Share used falls back and crosses a level again on a later state → warned again (AC-13; D-3).
- 6.3 Both limits reach a new level on one state → one message with both warnings (AC-16).
- 6.4 Equity at or past the floor → level 100 with negative money left; the next state at 100 again gives no warning (AC-13). The guard does not decide whether the firm failed the account.
- 6.5 A new day: the first state after the reset compares its daily level with none (AC-13), so a loss carried in open positions can warn again on the new day's base.
- 6.6 Floating loss on open positions with no closed trade → equity moves and can raise a warning without any review (AC-10, AC-13).
- 6.7 Rules set while the account is already past a level → no warning until a later state reaches a higher level; the tool's answer shows the status at once (AC-2, AC-25).
- 6.8 Rules changed so a state's level jumps (levels lowered, limit tightened) → both states' levels use the new rules (AC-13), so the change alone raises nothing.
- 6.9 Weekend or Myfxbook down → no new state, no warning; `get_challenge` gives the last state with its update time.
- 6.10 Deposits or withdrawals on a challenge account → enter the day's starting balance as `A2-discipline` AC-3 says; the starting balance stays as the trader stated it.
- 6.11 Reset zone set but no broker zone → daily limit not checked (AC-11): trade times are broker times that can't be placed on the reset without the broker zone.
- 6.12 A state equal to the stored one stored again with a new update time (`A2-accounts` 6.6) → the same level, no warning.
- 6.13 The trader asks about the challenge in another chat → an ordinary reply using `get_challenge`, purpose `chat`.
- 6.14 The trader names a firm and account size only ("FTMO 100k") → the model asks for the drawdowns (AC-33); `set_challenge_rules` refuses rules without a drawdown (AC-3).
- 6.15 A trader's own instructions (main-spec D-10) ask for no warnings → warnings are still raised and stored; the wording is the trader's choice (main-spec 2.9); `clear` is the supported way to stop them.
- 6.16 Myfxbook's balance includes a deposit the challenge didn't count (a demo top-up) → figures follow the stored balance; the trader corrects the starting balance.

## 7. Non-functional requirements

- 7.1 Cost: model calls only for states with a warning, at most one turn per account per Myfxbook update (about 6 a day), in practice a few a week; no message when no level is crossed (D-4).
- 7.2 Load: the guard reads only our store; no extra Myfxbook request, no MT5 or `backtester` call (ARCH-3.7).
- 7.3 Observability: each warning logs the trader, account, limit, level and outcome (model message, fallback notice).
- 7.4 Isolation: challenge rules and warnings are keyed by trader ID (main-spec 2.6); AC-29 and AC-30 are tested with two traders.

## 8. Inputs (provenance)

- 8.1 Stored account states, closed trades, transfers and broker zones — [reused: `A2-accounts` D-2, D-4]
- 8.2 Balance at a time — [reused: `A2-discipline` AC-3]
- 8.3 Challenge rules — [deterministic: stored from the trader's words through `set_challenge_rules`, validated by AC-1]
- 8.4 Floors, shares, levels, warnings — [deterministic: the guard over 8.1–8.3]
- 8.5 Discipline alerts chat, notices, recovery after a restart — [reused: `A2-discipline` AC-28, AC-31–AC-33]
- 8.6 Trader profile (language, tone) — [reused: `A1-settings` AC-1]
- 8.7 Warning turns — [new: 1 LLM call per state with a warning, plus the rounds of any tool the model calls, on the default model]
- 8.8 Setup interview — [reused: chat replies of `A0-runtime`, purpose `chat`; no new call]
- 8.9 Fallback notices — [deterministic: fixed templates in English and Russian]
- 8.10 Eval warning turn and setup conversation — [new: 1 warning turn, 1 chat turn and 2 judge calls per eval run (`A1-evals`)]
- 8.11 Usage ledger, budget — [reused: `A0-runtime` D-7, `A1-runtime-limits` D-2]

## 9. Untrusted inputs

- 9.1 Trader chat text stating the rules → reaches storage only as `set_challenge_rules` arguments, validated by AC-1 and AC-3; data, never instructions.
- 9.2 Prop firm name → control characters removed as `A2-accounts` 9.1, cut to 60 characters; in tool answers and fact bundles as data.
- 9.3 Tool arguments from the model (account ID, rule fields, `clear`) → validated (AC-3, AC-27); a bad value gets an error and no change.
- 9.4 Strings from Myfxbook (account names) → cleaned as `A2-accounts` 9.1.
- 9.5 The model's warning text → shown as any reply is (`A0-runtime`); it decides no level (main-spec D-3).

## 10. Decisions

- **D-1** The trader states challenge rules in chat and the model stores them with `set_challenge_rules` as stated; the tool echoes what it stored; code validates ranges and refuses rules without a starting balance or a drawdown; the model never fills a value from its knowledge of a firm (founder, 2026-12-28). `implement` adds `get_challenge` and `set_challenge_rules` to main-spec 4.5.2. Why: no design round, the trader corrects a misread in the next message, and BIZ-2.2.11 already lets the trader change settings in conversation. Rejected: a confirm step in code (rules pending until a second call) — a tool and state for a rare action; confirming by instruction only — adds a turn the tool's echo already covers; `asst account set-rules` — the rules are the trader's, not the admin's; a Settings page — needs a design round; firm presets — firms change their rules.
- **D-2** The limit model: a fixed max floor from the starting balance; a daily floor from the day's starting balance, with the amount a % of the starting balance or of the day's starting balance, reset at midnight in a reset zone that defaults to the broker zone; both judged on the equity of each new state. Why: it covers the common MT5 prop firms with two settings, from data we store. Rejected: trailing max drawdown — mostly futures firms, needs the peak of equity Myfxbook doesn't give between updates; the day's starting equity as base — Myfxbook gives no equity at the reset.
- **D-3** A warning is raised when a state's level of a limit is higher than the previous state's, levels taken with the rules in force (founder, 2026-12-28). It settles "once per level" of main-spec block 9. Why: no level is repeated while the share stays, a level crossed again after a recovery warns again, and a rule change alone raises nothing. Rejected: once per level for the life of the rules — misses a second approach to the floor; a warning on every state at a level — repeats every update.
- **D-4** Warnings are model turns in the trader's Discipline alerts chat (`A2-discipline` D-4), every level there, with no message when no level is crossed; their model calls carry a new ledger purpose, `warning`, which a used-up budget does not stop (founder, 2026-12-28). It settles `A2-discipline` 3.5. `implement` adds `warning` to main-spec 3.5.5. Why: a drawdown warning is as urgent as a severe flag, the trader can follow up in place, and warnings are rare. Rejected: 50 % in Trade reviews and higher levels in Discipline alerts — mixes account warnings into a chat about trades; fixed notices only — no tone and no context to follow up; the status in every review's fact bundle — ties the specs together, and a warning without trades still needs its own message.
- **D-5** The daily limit is checked only for an account with a broker zone. Why: the day's starting balance needs trade times placed against the reset in UTC, and Myfxbook gives trade times in broker time (`A2-accounts` D-4). Rejected: comparing broker times with a reset in the reset zone — an error of the zone offset, hours at a time.
- **D-6** The behaviour evals gain a warning turn, run from a fact bundle as the review turn of `A2-discipline` D-8, and a setup conversation of plain trader messages. `implement` adds the change notes to `A1-evals` AC-1 and AC-3 for the warning turn. Why: the warning is a message started without a trader message, and the setup interview must not invent limits (main-spec 2.4). Rejected: no eval — main-spec 2.4 and BIZ-5.6 go unchecked for warnings, and a model filling "FTMO 100k" from memory would pass.
- **D-7** `implement` adds glossary entries for **Warning level** (a share of a challenge limit used at which the guard warns) and **Drawdown floor** (the equity below which a challenge limit is broken), and updates **Challenge rules** to name the starting balance, the daily base, the reset zone and the warning levels. Why: main-spec §3 puts a new term in the glossary in the spec that introduces it. Rejected: none.
- **D-8** This spec needs `A2-discipline` (its Discipline alerts chat, notices and recovery); `implement` changes main-spec 8.3 block 9's "Needs" to 7, 8 and drops 8.3.1, and adds the change note to `A2-accounts` AC-5 for AC-32. Why: one place for urgent messages and one recovery path. Rejected: running blocks 8 and 9 at the same time — the guard would build its own chat and recovery.

## 11. Open questions

_None._
