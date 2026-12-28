# Plan: A2: challenge guard: challenge rules per account and drawdown warnings in chat

- Spec: [spec.md](spec.md) · Project: assistant · Branch: `feature/a2-challenge-guard` · Workflow: single-agent · Chunks: 2.1–2.2 | 2.3–2.4 | 2.5–2.6

## 1. Constraints

- 1.1 The branch needs `A2-discipline`'s code (spec D-8), merged to `main` in 630e104: `implement` creates `feature/a2-challenge-guard` from `main` (founder, 2026-12-28, planning item 1).
- 1.2 Onion layers: limits, levels and warnings are pure code in `domain/` with time passed in; no new port; wiring only in `entrypoints/` — skill `onion-architecture`, `assistant/main-spec` 2.3, D-3
- 1.3 Every new table has a `trader_id` column and every read filters by it; tools take no trader ID — `assistant/main-spec` 2.2, 2.6; spec 7.4, AC-29
- 1.4 The store is forward-only: new tables by `CREATE … IF NOT EXISTS`; a new column on an existing table goes into `ADDED_COLUMNS`, keeping every row — `assistant/src/assistant/adapters/store.py` docstring and `Store.open`
- 1.5 The guard reads only our store: no Myfxbook request, no MT5 or `backtester` call — spec 7.2
- 1.6 A value Myfxbook gave no field for is never 0 or a guess — `A2-accounts` AC-22; spec AC-10, AC-12
- 1.7 Times in tools and fact bundles are UTC (spec AC-27); a fallback notice shows times in the profile zone with the UTC offset, as `A2-discipline`'s notices do — `assistant/main-spec` 4.6.3
- 1.8 Figures shown (tools, fact bundle, notice): floors, equity or balance used, money left, day's starting balance and profit in the account currency with 2 decimals; shares used and profit share in % with 2 decimals; levels whole; levels are decided on unrounded shares (founder, 2026-12-28, planning item 3) — spec AC-9, AC-27
- 1.9 A trade or transfer stamped exactly at the reset belongs to the new day, so the day's starting balance leaves it out, as `A2-discipline`'s day start does (founder, 2026-12-28, planning item 2) — spec AC-6
- 1.10 Warnings ride `A2-discipline`'s review batches: a state with warnings becomes a `review_batches` row of kind `warning`, sent by `ChatService.review_due` / `_send_review`, so the wait for a running reply, sending once and recovery after a restart come from that path; the reply's first part is the `review` part with `"kind": "warning"`, so the chat app is unchanged (founder, 2026-12-28, planning item 4) — spec AC-20–AC-22, AC-24
- 1.11 The poll's write marks a new state for the guard when its account has challenge rules; the guard checks marked states on the service's notice tick, in `review_due` right after `check_batches`, so at start and at a reply's end too (founder, 2026-12-28, planning item 5) — spec AC-13, 3.8; `assistant/src/assistant/entrypoints/chat_api.py` `relay_notices`
- 1.12 Strings from Myfxbook and the trader, the prop firm name included, are data in requests, never instructions; logs carry no message text — spec 9.1–9.5, 7.3; `assistant/main-spec` 4.8.1
- 1.13 Keep the model facts true: a step that changes what the model is told updates the tool descriptions, `instructions/` and the tests that pin them — `assistant/CLAUDE.md` "Keep the model facts true"; a new tool also changes the offered-tool lists in `tests/test_profile_tools.py` and `tests/test_backtester_tools.py`, a new eval file `tests/test_eval_conversations.py` `NAMES` — `assistant/INSIGHTS.md`
- 1.14 Tests: names `test_cg_ac<n>_…` (one `n` per test, so `-k cg_ac<n>_` selects it); expected values from the spec or a hand calculation written beside them; no unmarked test phase over 0.2 s; `caplog.clear()` before the action under test; a test that enters the app's lifespan passes a fake `make_calendar` — skill `onion-architecture` Testing; `assistant/INSIGHTS.md`
- 1.15 At Finish, `implement` applies the doc changes the spec decided: D-1 (main-spec 4.5.2), D-4 (main-spec 3.5.5), D-7 (glossary), D-8 (main-spec 8.3 block 9 "Needs", drop 8.3.1)

## 2. Steps

### 2.1 [x] Compute floors, shares, levels and new warnings
- Covers: AC-1, AC-6, AC-7, AC-8, AC-9, AC-10, AC-11, AC-12, AC-13, AC-14
- Files: `assistant/src/assistant/domain/challenge.py` (new), `assistant/src/assistant/domain/discipline.py` (change), `assistant/tests/test_challenge.py` (new)
- Skills: onion-architecture
- Do: `domain/discipline.py` gains a public `balance_at(balance, trades, transfers, moment, local, *, at_too=False) -> Decimal | None`, the body of `_Facts.balance` (`A2-discipline` AC-3), which `_Facts.balance` then calls; `tests/test_discipline.py` must still pass. `domain/challenge.py` holds `ChallengeRules` (the AC-1 fields, ranges and defaults; `defaults_in_use()`), `merge(stored: ChallengeRules | None, given: Mapping[str, Any]) -> ChallengeRules` raising `RulesRefused(problems: list[str])` per AC-3, `last_reset(updated: datetime, zone: ZoneInfo) -> datetime` (AC-6), `LimitStatus(limit: Literal["daily", "max"], floor, basis: Literal["equity", "balance"], used, share, level: int | None, money_left, day_start: Decimal | None)` and `NotChecked(limit, reason)`, `limits(rules, state, day_start, broker_zone) -> list[LimitStatus | NotChecked]` (AC-7–AC-12), and `new_warnings(current, previous) -> list[LimitStatus]` (AC-13, AC-14, spec D-3; edge cases 6.1, 6.2, 6.4, 6.5, 6.8, 6.12). The day's starting balance is `balance_at` at `last_reset` with `at_too=True` (constraint 1.9), in broker time by the account's zone.
- Check: `uv run pytest -q tests/test_challenge.py tests/test_discipline.py && uv run lint-imports`
- Rulings: AC-13's pre-reset previous level is dropped by a separate `since_reset(previous, previous_updated, updated, zone)` (with `reset_zone_of(rules, broker_zone)`), since `new_warnings` takes no times; added `day_start_balance(rules, latest_balance, history, updated, broker_zone)` (latest state's balance, as `A2-discipline` AC-3) and `shown()` for constraint 1.8; rule field names `prop_firm`, `starting_balance`, `daily_drawdown_pct`, `daily_base`, `reset_zone`, `max_drawdown_pct`, `profit_target_pct`, `news_restriction` (`minutes_before`, `minutes_after`), `warning_levels` — the spec names none.

### 2.2 [x] Store challenge rules and offer `get_challenge` and `set_challenge_rules`
- Covers: AC-2, AC-3, AC-4, AC-5, AC-25, AC-26, AC-27, AC-28, AC-29
- Files: `assistant/src/assistant/adapters/store.py` (change), `assistant/src/assistant/app/ports.py` (change), `assistant/src/assistant/app/challenge_tools.py` (new), `assistant/src/assistant/app/tools.py` (change), `assistant/tests/test_challenge_tools.py` (new), `assistant/tests/test_profile_tools.py` (change), `assistant/tests/test_backtester_tools.py` (change)
- Skills: onion-architecture
- Do: table `challenge_rules` (`trader_id`, `account_id` primary key, `rules` as JSON, `updated_at`); `Store.challenge_rules(trader_id, account_id)`, `set_challenge_rules(trader_id, account_id, rules, now) -> bool` (false for another trader's account), `clear_challenge_rules(trader_id, account_id) -> bool`. `app/challenge_tools.py`: `challenge(store, trader_id, account_id)` (AC-25–AC-27, status from the latest stored state with 2.1's `limits`) and `set_rules(store, trader_id, account_id, fields, clear)` (AC-2–AC-4, the prop firm cleaned as spec 9.2); reuse `account_tools`' own-account check and not-connected answer (`A2-accounts` AC-21). Both join `TOOLS`, not code-callable, so every request offers them (AC-28); the `set_challenge_rules` description lists every AC-1 field with unit, range, required or not, and default (AC-5). Rounding per constraint 1.8.
- Check: `uv run pytest -q tests/test_challenge_tools.py tests/test_profile_tools.py tests/test_backtester_tools.py`
- Rulings: `set_rules` also takes `now` (the store needs it); the schema leaves rule fields untyped so `merge` can name every bad field at once (AC-3); a prop firm name over 60 characters is cut, not refused (spec 9.2); `clear` with fields, or a `null` field, is refused; `get_challenge` always answers `{"accounts": [...]}` as `get_account_state` does; `shown_limit(rules, result, broker_zone)` sits in `domain/challenge.py` so 2.3's `warning_bundle` reuses it.

### 2.3 [x] Check each new state and store its warnings
- Covers: AC-4, AC-13, AC-15, AC-17, AC-19, AC-31, AC-32
- Files: `assistant/src/assistant/adapters/store.py` (change), `assistant/src/assistant/app/ports.py` (change), `assistant/src/assistant/app/guard.py` (new), `assistant/src/assistant/domain/challenge.py` (change), `assistant/src/assistant/domain/reviews.py` (change), `assistant/tests/test_guard.py` (new), `assistant/tests/test_cli_accounts.py` (change)
- Skills: onion-architecture
- Do: `account_states` gains `guard TEXT` (`ADDED_COLUMNS`), set to `pending` by `_save_read` on the poll path (`review_at` given) when the account has a `challenge_rules` row (constraint 1.11). Table `challenge_warnings` (`trader_id`, `account_id`, `state_id`, `batch_id`, the AC-15 fields, `raised_at`). `app/guard.py` `check_guard(store, now) -> int`: for each `pending` state, oldest first, takes the rules in force and the state before it; in one write it stores the warnings of 2.1's `new_warnings`, adds a `review_batches` row with state `checked`, kind `warning` and the fact bundle (AC-17, from `domain/challenge.py` `warning_bundle(...) -> dict`) when there is a warning, and sets `guard` to `checked`; a state of an account whose rules were cleared is checked with no warning (AC-4). `domain/reviews.py` `Kind` gains `warning`. `remove_account` also deletes the account's challenge rules and warnings, and `asst account remove` prints the same lines as before (AC-32); this changes the done `A2-accounts` AC-5, so add its conventions 5.4 note (spec D-8).
- Check: `uv run pytest -q tests/test_guard.py tests/test_cli_accounts.py tests/test_account_store.py tests/test_account_poll.py`
- Rulings: `warning_bundle(account, rules, updated, results, warnings, broker_zone, raised_at)` gives top-level keys `account`, `prop_firm` ("not set" when unset), `warnings`, `limits` (only AC-17's fields; equity or balance used and the day's starting balance only in `warnings`), `warning_levels`; the checked state and the one before it both take the day's starting balance from the latest stored state's balance (2.1 ruling); warnings are stored unrounded with their `basis`.

### 2.4 [x] Send warnings to Discipline alerts, with a fallback notice
- Covers: AC-16, AC-18, AC-20, AC-21, AC-22, AC-23, AC-24, AC-29
- Files: `assistant/src/assistant/domain/usage.py` (change), `assistant/src/assistant/domain/chats.py` (change), `assistant/src/assistant/domain/reviews.py` (change), `assistant/src/assistant/domain/challenge.py` (change), `assistant/src/assistant/app/reviews.py` (change), `assistant/src/assistant/app/chat.py` (change), `assistant/tests/test_warning_messages.py` (new)
- Skills: onion-architecture
- Do: `Purpose.WARNING = "warning"` (spec D-4). `review_due` runs `check_guard` after `check_batches` (constraint 1.11). `chat_kind("warning")` is `alerts` (AC-16, `A2-discipline` AC-28). `_send_review` sends a `warning` batch as a reply whose first part is `ReviewPart` with `kind: "warning"` (a `NotRequired` key), started with purpose `warning` on the default model (AC-23); `_history` gives that part as a `<warning>` user turn, not `<review>`. A warning batch waits while an earlier batch of its account is not yet sent (AC-20). The AC-18 notice text lives in `domain/challenge.py` in English and Russian; `failed_notice` picks it by the part's kind. Log as spec 7.3 (limit, level, outcome), never message text.
- Check: `uv run pytest -q tests/test_warning_messages.py tests/test_review_messages.py`
- Rulings: a warning batch waits for any earlier `pending` or `checked` batch of its account (AC-20), so a review batch whose check keeps failing also holds back warnings; the AC-18 notice adds the account currency and "measured on the balance" for a balance-based figure (AC-10); `domain/reviews.py` helpers made public (`plain`, `given`, `local_time`) for the notice; also added the 5.4 note to done `A0-runtime` AC-27 and D-7 (`warning` purpose, D-4), as `A2-discipline` did for `review`.

### 2.5 [x] Extend the isolation check to challenge rules
- Covers: AC-30
- Files: `assistant/src/assistant/entrypoints/isolation.py` (change), `assistant/tests/test_isolation.py` (change)
- Skills: onion-architecture
- Do: as `A2-discipline` AC-42 is checked there (in-process tool calls against the target's store as each test trader): each test trader gets rules on its temporary account; as the caller, `get_challenge` and `set_challenge_rules` (set and `clear`) with the other's account ID must give the not-connected answer, and the other's rules must stay as stored. Cleanup in `finally`.
- Check: `uv run pytest -q tests/test_isolation.py`
- Rulings: a challenge tool call with the other trader's account ID must give the same refusal as for an unknown account, with each trader's own `get_challenge` as a positive control; the challenge test accounts are separate from the discipline check's.

### 2.6 [x] State the challenge principles and facts, add the two evals, run the evals
- Covers: AC-33, AC-34, AC-35, AC-36, AC-37
- Files: `assistant/instructions/assistant.md` (change), `assistant/instructions/facts/discipline.md` (change), `assistant/src/assistant/domain/evals.py` (change), `assistant/src/assistant/entrypoints/evals.py` (change), `assistant/evals/11_warning_daily_90.json` (new), `assistant/evals/12_challenge_setup.json` (new), `assistant/tests/test_instructions.py` (change), `assistant/tests/test_facts.py` (change), `assistant/tests/test_eval_files.py` (change), `assistant/tests/test_eval_run.py` (change), `assistant/tests/test_eval_conversations.py` (change)
- Skills: onion-architecture
- Do: a "Challenge rules" section per AC-33 and a "Warnings" section per AC-34, as principles with defaults (main-spec D-14), plus the `<warning>` tag rule as for `<review>`. The section names the AC-1 defaults and tells the model to give no example values, so the AC-37 reply's numbers have a source (founder, 2026-12-28, planning item 7). The AC-35 line goes into `facts/discipline.md` (planning item 6). An eval turn may hold `warning` (a fact bundle) in place of `message`; the eval adds a `checked` batch of kind `warning`, as it does for `review`. For AC-36, pick a whole money-left amount below 1,000, so a `contains` of its digits passes however the model formats it. A test checks the eval bundle has the keys `warning_bundle` gives (2.3). Add conventions 5.4 notes to the done `A1-evals` AC-1 and AC-3 (spec D-6), and to AC-12 and AC-16 (a warning's bundle is a number source and the judge's input, as a review's is). Last, deploy `local` and run `./asst.sh local eval` once. It must exit 0; an exit of 2 counts as not run (`assistant/CLAUDE.md` "Behaviour evals").
- Check: `uv run pytest -q tests/test_instructions.py tests/test_facts.py tests/test_eval_files.py tests/test_eval_run.py tests/test_eval_conversations.py`
- Rulings: the eval bundle comes from the real `warning_bundle`, money left 437.00 (`contains` `daily`, `437`), chosen so 437 appears in no other figure; the instructions also tell the model to call `get_challenge` first, to name fields "starting balance", "daily drawdown", "max drawdown" (AC-37), and to say when a figure is measured on the balance (AC-10); a `warning` eval turn is validated for the fields the service reads.

## 3. Verification

- AC-1 — `uv run pytest -q tests/test_challenge.py -k cg_ac1_`
- AC-2 — `uv run pytest -q tests/test_challenge_tools.py -k cg_ac2_`
- AC-3 — `uv run pytest -q tests/test_challenge_tools.py -k cg_ac3_`
- AC-4 — `uv run pytest -q tests/test_challenge_tools.py tests/test_guard.py -k cg_ac4_`
- AC-5 — `uv run pytest -q tests/test_challenge_tools.py -k cg_ac5_`
- AC-6 — `uv run pytest -q tests/test_challenge.py -k cg_ac6_`
- AC-7 — `uv run pytest -q tests/test_challenge.py -k cg_ac7_`
- AC-8 — `uv run pytest -q tests/test_challenge.py -k cg_ac8_`
- AC-9 — `uv run pytest -q tests/test_challenge.py -k cg_ac9_`
- AC-10 — `uv run pytest -q tests/test_challenge.py -k cg_ac10_`
- AC-11 — `uv run pytest -q tests/test_challenge.py tests/test_challenge_tools.py -k cg_ac11_`
- AC-12 — `uv run pytest -q tests/test_challenge.py -k cg_ac12_`
- AC-13 — `uv run pytest -q tests/test_challenge.py tests/test_guard.py -k cg_ac13_`
- AC-14 — `uv run pytest -q tests/test_challenge.py -k cg_ac14_`
- AC-15 — `uv run pytest -q tests/test_guard.py -k cg_ac15_`
- AC-16 — `uv run pytest -q tests/test_warning_messages.py -k cg_ac16_`
- AC-17 — `uv run pytest -q tests/test_guard.py -k cg_ac17_`
- AC-18 — `uv run pytest -q tests/test_warning_messages.py -k cg_ac18_`
- AC-19 — `uv run pytest -q tests/test_guard.py -k cg_ac19_`
- AC-20 — `uv run pytest -q tests/test_warning_messages.py -k cg_ac20_`
- AC-21 — `uv run pytest -q tests/test_warning_messages.py -k cg_ac21_`
- AC-22 — `uv run pytest -q tests/test_warning_messages.py -k cg_ac22_`
- AC-23 — `uv run pytest -q tests/test_warning_messages.py -k cg_ac23_`
- AC-24 — `uv run pytest -q tests/test_warning_messages.py -k cg_ac24_`; the chat app shows the reply through its unchanged `review` part (`A2-discipline` AC-29)
- AC-25 — `uv run pytest -q tests/test_challenge_tools.py -k cg_ac25_`
- AC-26 — `uv run pytest -q tests/test_challenge_tools.py -k cg_ac26_`
- AC-27 — `uv run pytest -q tests/test_challenge_tools.py -k cg_ac27_`
- AC-28 — `uv run pytest -q tests/test_challenge_tools.py -k cg_ac28_`
- AC-29 — `uv run pytest -q tests/test_challenge_tools.py tests/test_warning_messages.py -k cg_ac29_`
- AC-30 — `uv run pytest -q tests/test_isolation.py -k cg_ac30_`
- AC-31 — `uv run pytest -q tests/test_guard.py -k cg_ac31_`
- AC-32 — `uv run pytest -q tests/test_cli_accounts.py -k cg_ac32_`
- AC-33 — `uv run pytest -q tests/test_instructions.py -k cg_ac33_`
- AC-34 — `uv run pytest -q tests/test_instructions.py -k cg_ac34_`
- AC-35 — `uv run pytest -q tests/test_facts.py -k cg_ac35_`
- AC-36 — `uv run pytest -q tests/test_eval_files.py tests/test_eval_run.py -k cg_ac36_`; then the one `./asst.sh local eval` run of step 2.6 exited 0 with the warning conversation passed
- AC-37 — `uv run pytest -q tests/test_eval_files.py -k cg_ac37_`; then the same run with the setup conversation passed

## 4. Open findings

- [-] R1.1 rule: tests citing done `A1-backtests-in-chat` AC-1/AC-2, `A1-settings` AC-16 and `A1-evals` AC-26 changed expected values (two more offered tools, two more eval files) with no 5.4 note — `assistant/tests/test_backtester_tools.py`, `test_profile_tools.py`, `test_eval_conversations.py` — rejected: conventions 3.4 asks for a note only where an item becomes untrue; the change only adds, and each cited text stays literally true, as the reviewer found.
