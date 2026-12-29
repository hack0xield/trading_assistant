# A2: discipline: rules over traders' trades, flags, and trade reviews in chat

- Status: done
- Stage: `A2.2` (block 8 of `assistant/main-spec`) — Done when, for this spec: on the server, a trade without a stop loss closes on the founder's connected test account; after Myfxbook's next update, the founder's "Discipline alerts" chat holds a review that names the missing stop loss, and `get_flags` returns that flag. The stage's "Done when" in `roadmap-assistant.md` also needs `A2-challenge-guard`.
- Sources: founder's interview (2026-12-28: one message per batch of new trades, written by the model on its own; batches with no flag get a fixed notice and no model call; severe flags go to their own chat; all other **[P]** answers accepted; planning review changes to AC-9–AC-12 and AC-37 approved the same day; implementation changes to AC-10, AC-11, 6.4 and 6.16 approved the same day); `roadmap-assistant.md` A2.2 and the A2 "Done when"; BIZ-1.6, BIZ-2.2.6, BIZ-2.2.11, BIZ-5.1–5.3, BIZ-5.6, BIZ-5.7, BIZ-9.1, BIZ-10.5, BIZ-10.6; `assistant/main-spec` block 8, 2.2–2.4, 2.8, 2.9, 3.3.1, 3.3.2, 3.5.1, 3.5.2, 3.5.5, 4.5.2, 4.6.1–4.6.3, 4.7.2, D-3, D-6, D-10, D-14; `A2-accounts` AC-12, AC-15, AC-17–AC-21, AC-23, 6.9, D-2–D-4; `A1-settings` AC-1, AC-11, AC-28, AC-30; `A1-runtime-limits` D-2; `A0-runtime` AC-10, AC-13, AC-25; `A1-backtests-in-chat` D-2 (notices); `A1-evals` AC-1, AC-3, AC-12, AC-16; guide `docs/guides/account-source.md` 4.2, 4.3; `assistant/INSIGHTS.md` (Myfxbook entries of 2026-12-25); Myfxbook `get-history.json` fields `sl`, `tp` (`assistant/tests/data/myfxbook/get-history.json`)
- Supersedes: —
- Changed later: `A2-closed-trade-values` (2026-12-29, after this spec was done): stage "Done when" (its trade must have been seen open), AC-1, AC-2, AC-5, AC-39, AC-40, 6.1, 6.2, D-5

## 1. Problem and motivation

- 1.1 The assistant sees a trader's account (`A2-accounts`) but never says anything about how the trader trades: a trade with no stop loss, a revenge entry after a loss or an eleventh trade in a day pass unremarked unless the trader asks (BIZ-5.1–5.3).
- 1.2 Myfxbook updates an account about every 4.5 h (guide 4.2), so new closed trades reach us in batches hours after they close; a coach can only comment on each batch once it arrives.
- 1.3 Users: the trader, who gets reviews in chat and changes the rules' thresholds in conversation; the assistant, which words the reviews; the service, which decides every flag in code (main-spec D-3).

## 2. Goals

- 2.1 Nine discipline rules in code, each with a default threshold the trader can change or turn off (BIZ-5.3, BIZ-2.2.6, BIZ-5.7).
- 2.2 A review of each batch of new closed trades, written by the model on its own into one of two chats by severity; a fixed notice with no model call when nothing was broken (D-2, D-3).
- 2.3 Flags stored with the data that triggered them, readable through `get_flags` (main-spec 3.3.2, 4.5.2).
- 2.4 Stop loss and take profit of closed trades stored, so the rules and the model can use them (D-6).

## 3. Non-goals

- 3.1 Trading off-plan (BIZ-5.3) — needs the trading plan (allowed setups, instruments, news window, BIZ-2.2.7), which onboarding builds in A4.2.
- 3.2 A Settings page section for the rules — needs a design round (main-spec D-11); the trader changes them in chat (D-1).
- 3.3 Risk, R:R and size checks on open positions — Myfxbook gives no current price, and whether it shows open positions at all is not settled (guide 4.3); positions get only `no_stop_loss` and `open_positions` (AC-6, AC-12).
- 3.4 End-of-day and weekly review with a discipline score (BIZ-5.5) — not planned (`roadmap-assistant.md` 3.1).
- 3.5 Challenge rules and drawdown warnings (BIZ-2.4, BIZ-5.4) — `A2-challenge-guard`, which decides whether its warnings use the chats of AC-28.
- 3.6 Reviews of trades stored before this feature is deployed, or read by `asst account add` — old history, not new trading (AC-17).
- 3.7 Rules over all of a trader's accounts together (one daily loss over two accounts) — each account is checked on its own (AC-4); a second account is rare while only the founder trades.
- 3.8 Severity changed by the trader — fixed in code for now (D-3).
- 3.9 Push notifications for reviews — `A3-push` (main-spec 6.6).
- 3.10 Remembering a trader's recurring mistakes across reviews (BIZ-8.3) — A4.3; `get_flags` gives the history on request.
- 3.11 Recomputing stored flags after a rule change — a flag records what was checked then (AC-21).

## 4. User stories

- 4.1 As a trader, I close a trade without a stop loss; after Myfxbook's next update, my "Discipline alerts" chat gets a review that names the trade and the missing stop loss, in my tone, and I can ask about it there.
- 4.2 As a trader, I trade a clean session; my "Trade reviews" chat gets one line saying how many trades were reviewed and that no rule was broken, and it costs no tokens.
- 4.3 As a trader, I say "I risk up to 2 % per trade, and don't count overtrading", so that the assistant sets `risk_per_trade` to 2 and turns `overtrading` off for my next reviews.

## 5. Acceptance criteria

### Terms the rules use

- **AC-1** The rules shall take a closed trade's net result as its profit plus commission plus swap, and count it as losing when its net result is below 0. *Changed after this spec was done, by `A2-closed-trade-values` AC-7 (D-3), 2026-12-29: the swap is not added, since Myfxbook's profit already includes it.* *Changed after this spec was done, by `A2-closed-trade-values` AC-7 (AC-14), 2026-12-29: the commission is not added either, since the test of AC-14 showed Myfxbook's profit already includes it.*
- **AC-2** The rules shall take a trade's risk as `|open price − stop loss| × |profit ÷ (close price − open price)|` in the account currency when the stop loss lies on the losing side of the open price, and as 0 when it lies at the open price or on the winning side; its risk % is that risk divided by the balance at its open, times 100 (D-5). *Changed after this spec was done, by `A2-closed-trade-values` AC-1–AC-4, AC-8 (D-1–D-3), 2026-12-29: the profit is taken without the swap, and the stop loss is the one of AC-1–AC-4 there.* *Changed after this spec was done, by `A2-closed-trade-values` AC-8 (AC-14), 2026-12-29: the profit is also taken without the commission, which the test of AC-14 showed it includes.*
- **AC-3** The rules shall take the balance at a time as the balance of the account's latest stored state minus the net result of every stored trade closed, and the amount of every stored transfer made, after that time; the balance at a trade's open and at a day's start are this balance at those times.
- **AC-4** The rules shall check each account on its own, and count days in the trader's profile time zone for an account with a broker zone and in broker time for one without (`A2-accounts` D-4).
- **AC-5** IF a value a rule needs for a trade or position is not provided, or its close price equals its open price where risk is needed, THEN the rules shall raise no flag of that rule for it, and the review's fact bundle shall name the rule as not checked for it and the missing value. *Changed after this spec was done, by `A2-closed-trade-values` AC-7 (AC-14), 2026-12-29: the net result no longer uses the commission or the swap, so only a missing profit leaves it not provided.*

### Rules and defaults

The rule IDs, severities and defaults below are what `get_discipline_rules`, `update_discipline_rules` and `get_flags` use (AC-19, AC-20, AC-37). A threshold is the trader's value where the trader set one (AC-20), else the default.

- **AC-6** WHEN a reviewed trade or a newly seen open position has no stop loss, the rules shall raise `no_stop_loss`, severity severe, which has no threshold. (covers BIZ-5.3, BIZ-2.2.6)
- **AC-7** WHEN a reviewed trade's risk % is above the `risk_per_trade` threshold, default 1 %, the rules shall raise `risk_per_trade`, severity severe, on that trade. (covers BIZ-5.3, BIZ-2.2.6)
- **AC-8** WHEN the net results of an account's trades closed on one day add up to a loss larger than the `daily_loss` threshold, default 3 %, of that day's starting balance, the rules shall raise `daily_loss`, severity severe, on the trade whose close made the loss pass the threshold, once per account and day. (covers BIZ-2.2.6)
- **AC-9** WHEN a reviewed trade opens 0 to the `revenge_entry` threshold, default 15, minutes after the close of a losing trade of the same account, both ends included, in whole minutes as Myfxbook gives times, the rules shall raise `revenge_entry`, severity minor, on it. (covers BIZ-5.3)
- **AC-10** WHEN a reviewed trade has a reference loss, and its risk % is more than the `size_after_loss` threshold, default 1.5, times that losing trade's risk % (or, where either risk % can't be computed and both trades are on the same symbol, its volume is more than the threshold times that trade's volume; a reference loss whose risk % is 0 (AC-2) counts as one whose risk % can't be computed, so on another symbol it gives no flag), the rules shall raise `size_after_loss`, severity minor, on it; its reference loss is the account's latest losing trade closed at or before the reviewed trade opened, and it has none when another trade of the account opened between that close and its open. (covers BIZ-5.3)
- **AC-11** WHEN a poll stores trades or positions after which the number of an account's trades opened on one day (closed trades and open positions, every stored one) is above the `overtrading` threshold, default 10, while before that poll it was at or under the threshold, the rules shall raise `overtrading`, severity minor, once per account and day (AC-16), on the earliest-opened reviewed closed trade of that day that this poll stores, or, where it stores only positions for that day, on the earliest-opened reviewed closed trade of that day that the next poll storing one brings; a position and a closed trade of the account with the same symbol, side, volume, open time and open price count as one trade; the counts before and after a poll use the threshold in force when the poll is checked, so a day already above it before the poll gets no flag (its trades stored by `asst account add`, the rule turned on or the threshold lowered later). (covers BIZ-5.3, BIZ-2.2.6)
- **AC-12** WHEN a reviewed trade or a newly seen open position opens while, counting it, more positions of the account are open than the `open_positions` threshold, default 3, the rules shall raise `open_positions`, severity minor, on it; open spans come from stored closed trades and the open positions of stored states, a position and a closed trade that match as in AC-11 count as one trade, a position with no matching closed trade counts as open until the update time of the last stored state that shows it, and a trade closed in the minute another opens does not overlap it. (covers BIZ-2.2.6)
- **AC-13** WHEN a reviewed trade has a stop loss and a take profit on opposite sides of its open price, and `|take profit − open price| ÷ |open price − stop loss|` is below the `risk_reward` threshold, default 1.0, the rules shall raise `risk_reward`, severity minor, on it. (covers BIZ-2.2.6)
- **AC-14** WHEN a reviewed trade opens after at least the `losses_in_row` threshold, default 3, of the account's trades closed earlier the same day were losing in a row, with no trade that was not losing closed between them and its open, the rules shall raise `losses_in_row`, severity minor, on it. (covers BIZ-2.2.6)
- **AC-15** WHEN the rules raise a flag, the service shall store it for the trader with its rule ID, severity, threshold, measured value, account, the trade or position it is raised on, the earlier trades the rule used (such as the losing trade before a revenge entry) and the time it was raised.
- **AC-16** The rules shall raise each rule at most once per trade or position, and `overtrading` and `daily_loss` at most once per account and day, across polls and restarts.
- **AC-17** The rules shall check only the closed trades and the open positions that a poll stores after this feature is deployed, never those `asst account add` stores, and shall use every stored trade and state of the account to compute them.

### Thresholds (BIZ-5.7)

- **AC-18** WHILE a trader has never changed a rule, the rules shall use, for that trader, every rule on with the defaults of AC-6–AC-14. (covers BIZ-5.7)
- **AC-19** WHEN the model calls `get_discipline_rules`, the tool shall return, for each rule, its ID, what it checks, its severity, whether it is on, its threshold with unit, its default and its allowed range, for the session's trader.
- **AC-20** WHEN the model calls `update_discipline_rules` with one or more rule IDs, each with a threshold, `off`, `on` or `default`, the tool shall store them for the session's trader and return the rules as stored; IF a rule ID is unknown or a threshold is outside its range (`risk_per_trade` 0.1–20 %, `daily_loss` 0.5–50 %, `revenge_entry` 1–1,440 min, `size_after_loss` 1.1–10, `overtrading` 1–200 trades, `open_positions` 1–100, `risk_reward` 0.1–10, `losses_in_row` 2–20, `no_stop_loss` `on` or `off` only **[P]**), THEN it shall store nothing and return an error that names the rule and its range. (covers BIZ-2.2.11, BIZ-5.7)
- **AC-21** WHEN a trader's rules change, the rules shall use the new values for trades and positions checked afterwards, and every flag already stored shall stay as it was.
- **AC-22** The rules shall apply a trader's thresholds to every account of that trader.

### Review messages

- **AC-23** WHEN a poll stores reviewed closed trades for an account and the rules raise no flag on them or on the positions it stores, the service shall add to the trader's Trade reviews chat one notice, in the trader's profile language, that names the account, the number of trades reviewed, that no rule was broken and Myfxbook's update time, with no model call. (covers BIZ-5.2)
- **AC-24** WHEN a poll stores reviewed trades or positions for an account and the rules raise at least one flag on them and none is severe, the service shall start one model turn in the trader's Trade reviews chat with the batch's fact bundle. (covers BIZ-5.1, BIZ-5.2, BIZ-9.1)
- **AC-25** WHEN a poll stores reviewed trades or positions for an account and the rules raise at least one severe flag on them, the service shall start one model turn in the trader's Discipline alerts chat with the fact bundle of the whole batch. (covers BIZ-5.1, BIZ-5.2, BIZ-9.1)
- **AC-26** The fact bundle of a batch shall hold the account's name, currency, balance and Myfxbook update time; each reviewed trade with symbol, side, volume, open and close time, open and close price, stop loss, take profit and net result; each newly seen position with its AC-15 fields of `A2-accounts`; each flag with its AC-15 fields; and the rules not checked with the value each lacked (AC-5); and nothing else. (main-spec 3.5.2)
- **AC-27** IF a batch holds more than 20 reviewed trades **[P]**, THEN its fact bundle shall hold in full the flagged trades and the earlier trades their flags used, and give the rest as their count and total net result.
- **AC-28** WHEN the service adds a trader's first review message for a chat that doesn't exist yet, it shall create that chat with a title in the trader's profile language that names trade reviews (Trade reviews) or discipline alerts (Discipline alerts), and add later messages of that kind to the same chat. (D-4)
- **AC-29** The chat app shall show a review the model wrote as an assistant message with no trader message before it, and a notice of AC-23 or AC-31 as the chat app shows notices, each without a reload (`A0-runtime` AC-25), its chat moving to the top of the chat list (`A0-runtime` AC-10).
- **AC-30** WHEN the trader writes in a review chat, the model request for the reply shall hold that chat's earlier reviews with their fact bundles and its notices.
- **AC-31** IF a review's model turn fails (provider error, refusal, or a reply with no text), THEN the service shall add to the same chat a notice, in the trader's profile language, that lists each flag of the batch with its rule, the trade's symbol and close time, the measured value and the threshold.
- **AC-32** WHILE a reply is running in a review chat, the service shall start a review turn in that chat only after that reply has ended.
- **AC-33** IF the service stops after a poll stored a batch and before the batch's review message or notice was added, THEN the service shall add it once after it starts again.
- **AC-34** The service shall put each reviewed trade and each flag in at most one review message or notice.
- **AC-35** The service shall run review turns with the default model and effort (`A1-settings` AC-28), and record each of their model calls in the usage ledger with the trader and purpose `review` (D-7).
- **AC-36** WHILE a trader's monthly budget is used up, the service shall still add that trader's reviews and notices (`A1-runtime-limits` D-2). (covers BIZ-10.6)

### Tools for the model

- **AC-37** WHEN the model calls `get_flags` with an account ID and an optional day range, the tool shall return, oldest first, the stored flags of that account raised on those days, each with its AC-15 fields and the trade's or position's symbol, side, volume, open and close time; days are UTC days of the time each flag was raised, as the UTC day range of `get_account_trades` (`A2-accounts` AC-23), also for an account without a broker zone, since the raised time is our own clock **[P]**; without a range, the 30 days ending today; with the cut at 200 entries, the account-ID error for a trader with more than one account and the no-such-account answer of `A2-accounts` AC-18, AC-20 and AC-21. (covers BIZ-8.2)
- **AC-38** WHEN the service builds a model request for a chat reply or a review turn, it shall offer the model `get_flags`, `get_discipline_rules` and `update_discipline_rules` beside the tools it already offers.
- **AC-39** WHEN a poll stores a closed trade, the poller shall store its stop loss and take profit, Myfxbook's `0` as none. (D-6) *Changed after this spec was done, by `A2-closed-trade-values` AC-1–AC-4 (D-1, D-2), 2026-12-29: a closed trade's `0` is no longer none; the matched open position decides, else the value is not provided.*
- **AC-40** The `get_account_trades` tool shall give each closed trade's stop loss and take profit, as none where the trade had none, and as not provided for a trade stored before they were stored. (D-6) *Changed after this spec was done, by `A2-closed-trade-values` AC-5, AC-6 (D-1, D-2), 2026-12-29: none only when its open position last showed none; not provided also when Myfxbook gave 0 and no open position tells.*

### Isolation and persistence

- **AC-41** The tools and review messages shall read and change only the session's or the reviewed account's trader's rules, flags and review chats; no answer holds another trader's. (covers BIZ-10.5)
- **AC-42** WHEN the isolation check (`A0-runtime` AC-13) runs, it shall also try, as each test trader, to read the other's flags and rules and to change the other's rules, and fail if any is returned or changed. (covers BIZ-10.5)
- **AC-43** The rules, flags, reviews and review chats shall survive a restart and a redeploy of the `assistant` service.

### Instructions and evals

- **AC-44** The assistant instructions shall state, as principles with defaults (main-spec D-14), that a review gives severe flags first, then minor ones, each with the trade it concerns and its measured value against its threshold, then the other trades briefly; adds no violation the fact bundle lacks and leaves none out; quotes numbers only from the fact bundle or tools; names Myfxbook's update time and that the trades closed before it; follows the profile's tone (BIZ-5.6); and may say the trader can change a rule's threshold in chat. (covers BIZ-5.2, BIZ-5.6)
- **AC-45** The behaviour evals shall include a review turn, run on profile `en`/`soft`/`short` with a fact bundle that holds one `no_stop_loss` flag, that fails unless the reply names the trade's symbol and the missing stop loss, passes the number check against the fact bundle (`A1-evals` AC-12) and passes the tone judge (`A1-evals` AC-16). (D-8)

## 6. Edge cases

- 6.1 Stop loss moved to break-even or into profit before close → risk 0, R:R not checked, no flag; Myfxbook gives the stop loss at close only **[P]**, so a moved stop is invisible. Accepted. *Changed after this spec was done, by `A2-closed-trade-values` AC-1, AC-2, 2026-12-29: the stop loss is the one Myfxbook gave at close or, when it gave 0, the one last seen while open.*
- 6.2 Stop loss removed before close → `no_stop_loss`, even if one was set at entry. Accepted, same reason. *Changed after this spec was done, by `A2-closed-trade-values` AC-2, AC-3, 2026-12-29: flagged only when the stop loss was already missing in the last stored state that shows the position open.*
- 6.3 Trade times cut to the minute (`A2-accounts`): a trade opened in the minute a loss closed counts as opened after it (AC-9, AC-10, AC-14) **[P]**.
- 6.4 One day's trades split across two batches (Myfxbook updated mid-day) → day rules count every stored trade of the day; when the later batch takes the day above the `overtrading` threshold, its earliest-opened trade of that day carries the flag, even if the earlier batch holds trades opened after it, once (AC-11, AC-16).
- 6.5 A batch spanning two days → day rules per day (AC-4).
- 6.6 A trade with net result exactly 0 → not losing; it ends a run of losses (AC-1, AC-14).
- 6.7 A no-stop-loss position later closes → its closed trade is checked too and may get a second `no_stop_loss`; Myfxbook gives no ticket to tie them **[P]**. Rare, since positions are seldom seen (guide 4.3).
- 6.8 A trade Myfxbook later shows changed, stored as a new entry (`A2-accounts` 6.9) → reviewed again. Rare, accepted.
- 6.9 Deposits and withdrawals → not trades; they enter balances only (AC-3).
- 6.10 A poll that brings only new positions and no flag → no message (AC-23 needs closed trades).
- 6.11 An account removed (`asst account remove`) with a review pending → no review; its flags go with its data **[P]**.
- 6.12 The trader asks for a review in another chat → an ordinary reply using `get_flags` and `get_account_trades`, purpose `chat`.
- 6.13 A trader's own instructions (main-spec D-10) ask for no warnings → reviews are still added and flags stored; the model's wording under those instructions is the trader's choice (main-spec 2.9); turning rules off is the supported way.
- 6.14 The trader deletes a review chat, if the chat app allows it → the next review of that kind creates a new one (AC-28).
- 6.15 With the default threshold, a trade opened 15 minutes after a loss closed → `revenge_entry`; 16 minutes after → none (AC-9).
- 6.16 A position seen open in one poll and closed by a later one → counted once by AC-11 and AC-12, not as a position and a trade; if the position's poll took the day above the `overtrading` threshold, the next poll that brings a closed trade of that day carries the flag on its earliest-opened one, which may be that position's own closed trade (AC-11).
- 6.17 A position that leaves the stored states with no matching closed trade (history cap, changed values) → open until the update time of the last state that shows it (AC-12).

## 7. Non-functional requirements

- 7.1 Cost: model calls only for batches with a flag, at most one review turn per account per Myfxbook update (about 6 a day at Myfxbook's ~4.5 h updates), plus any tool rounds the model takes; clean batches cost no tokens (D-3).
- 7.2 Load: the rules read only our store; no extra Myfxbook request, no MT5 or `backtester` call (ARCH-3.7).
- 7.3 Observability: each review logs the trader, account, number of trades, flags by rule, and outcome (model review, notice, fallback notice).
- 7.4 Isolation: rules, flags and review chats are keyed by trader ID (main-spec 2.6); AC-41 and AC-42 are tested with two traders.

## 8. Inputs (provenance)

- 8.1 Stored states, closed trades, transfers and positions — [reused: `A2-accounts` D-2]
- 8.2 Stop loss and take profit of closed trades — [deterministic: fields `sl` and `tp` of the Myfxbook history the poller already reads; no new request]
- 8.3 Flags, risk, balances and day counts — [deterministic: the rules over 8.1, 8.2 and the trader's thresholds]
- 8.4 Trader profile (language, tone, time zone) — [reused: `A1-settings` AC-1]
- 8.5 Review turns — [new: 1 LLM call per batch with a flag, plus the rounds of any tool the model calls, on the default model]
- 8.6 Notices for clean batches and failed turns — [deterministic: fixed templates in English and Russian]
- 8.7 Eval review turn — [new: 1 review turn and 1 judge call per eval run (`A1-evals`)]
- 8.8 Usage ledger, budget — [reused: `A0-runtime` D-7, `A1-runtime-limits` D-2]

## 9. Untrusted inputs

- 9.1 Strings from Myfxbook (account names, symbols) → cleaned as `A2-accounts` 9.1; in the fact bundle and notices as data, never instructions.
- 9.2 Tool arguments from the model (rule IDs, thresholds, account ID, day range) → validated against AC-20 and `A2-accounts` 9.3; a bad value gets an error and no change.
- 9.3 Trader chat text asking to change or read another trader's rules or flags → the tools take no trader ID (main-spec 2.2; AC-41).
- 9.4 The model's review text → shown as any reply is (`A0-runtime`); it decides no flag (main-spec D-3).

## 10. Decisions

- **D-1** Thresholds are per trader and changed in chat through `get_discipline_rules` and `update_discipline_rules`; every rule has a default and can be turned off (BIZ-5.7). `implement` adds both tools to main-spec 4.5.2. Why: no design round is needed, and BIZ-2.2.11 already lets the trader change settings in conversation. Rejected: a Settings page section now — needs a design round (main-spec D-11); per account thresholds — personal risk rules belong to the trader (BIZ-2.2.6).
- **D-2** A review covers one batch: the reviewed trades and positions one poll stores for one account (founder, 2026-12-28). Why: Myfxbook delivers trades in batches about 4.5 h apart, so one message per batch keeps a revenge entry next to the loss before it, and costs one model call per batch, not per trade. Rejected: one message per trade — several messages at once, each a model call, none seeing the others.
- **D-3** Code sorts a batch into three cases (founder, 2026-12-28): no flag → a fixed notice in Trade reviews, no model call; only minor flags → a model review in Trade reviews; any severe flag → a model review of the whole batch in Discipline alerts. Severe: `no_stop_loss`, `risk_per_trade`, `daily_loss`; the other six are minor, fixed in code. Why: a clean account costs no tokens, and a severe problem is never buried among routine reviews. Rejected: a model review of clean batches too — tokens for "all fine" and noise; no message on clean batches — silence looks like a broken poller; a batch with both kinds split into two messages — two model calls and a split story.
- **D-4** Proactive reviews go into two standing chats per trader, Trade reviews and Discipline alerts, created at their first message (founder, 2026-12-28). It settles "one of the trader's chats" of main-spec 3.5.1 and 4.6.1 for reviews; `implement` updates 4.6.1. Why: reviews never land in the middle of a backtest conversation, and the trader can follow up in place. Rejected: the trader's most recent chat — mixes topics; one chat per account — two accounts are rare now.
- **D-5** Risk is computed from the trade itself: money per price unit is `|profit ÷ (close − open)|`, times the stop distance (AC-2). Why: Myfxbook gives no contract size or tick value, and `backtester`'s symbol specs are for our demo broker, not the trader's. Rejected: symbol specs from `backtester` — another broker's contracts, and `assistant` would need them per symbol; asking the trader for contract sizes — friction for each symbol. *Changed after this spec was done, by `A2-closed-trade-values` AC-8 (D-3), 2026-12-29: the profit is taken without the swap.*
- **D-6** Stop loss and take profit of closed trades are stored from the history the poller already reads, and `get_account_trades` returns them. It changes the done `A2-accounts` AC-17 (change note added). Why: `no_stop_loss`, `risk_per_trade` and `risk_reward` need them, and the model needs them to discuss a review. Rejected: a second Myfxbook read — the fields are already in the answer.
- **D-7** Review model calls carry a new ledger purpose, `review`; like every purpose but `chat`, a used-up budget does not stop them (`A1-runtime-limits` D-2). `implement` adds `review` to main-spec 3.5.5. Why: reviews show apart in `asst usage`. Rejected: purpose `alert` — that is pattern alerts (A4.1).
- **D-8** The behaviour evals gain a review turn: a conversation file may name a fact bundle that the eval hands the service as a review turn. It changes the done `A1-evals` AC-1 and AC-3 (change notes added). Why: the review is the model's first message started without a trader message, and its numbers and tone need the same checks. Rejected: no eval — main-spec 2.4 and BIZ-5.6 would go unchecked for reviews.
- **D-9** `implement` adds glossary entries for **Discipline rule** (main-spec 3.3.1), **Trade review** (a message about one batch of new closed trades), **Severe flag**, **Proactive message** (main-spec 3.5.1) and **Fact bundle** (main-spec 3.5.2), which this spec is the first to build. Why: main-spec §3 puts a new term in the glossary in the spec that introduces it. Rejected: none.

## 11. Open questions

_None._
