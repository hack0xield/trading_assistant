# A3: morning brief: the day's calendar and the platform's demo runs in chat on trading days

- Status: done
- Stage: `A3.1` (block 10 of `assistant/main-spec`). Done when, for this spec: on the server, the founder's Morning brief chat gets a brief at the profile's brief time on 5 trading days in a row; its events match `asst calendar list` for the brief's 24 h, and its run figures match `backtester`'s summary `since` of each run. The stage's "Done when" in `roadmap-assistant.md` also needs `A3-reminders`.
- Sources: founder's interview (2026-12-29: runs stated plainly as the platform's, not the trader's; expected volatility in words from the calendar's high-impact events; all other **[P]** answers accepted; planning answers 2026-12-29: AC-8 wins over AC-22's catch-up, runs read in up to 3 list calls, the since date is the UTC date of the since time, untimed events on the window's UTC dates are listed); `roadmap-assistant.md` A3.1 and the A3 "Done when"; BIZ-1.7, BIZ-2.2.5, BIZ-2.2.8, BIZ-2.2.11, BIZ-2.2.13, BIZ-4.1, BIZ-5.6, BIZ-8.2, BIZ-9.1, BIZ-10.4–10.6; ARCH-5.2, ARCH-5.5, ARCH-7.3, ARCH-7.6; glossary **Morning brief**; `assistant/main-spec` block 10, 2.3, 2.4, 2.8, 3.4.1, 3.5.1, 3.5.2, 3.5.5, 4.4.3, 4.5.2, 4.5.3, 4.6.1–4.6.3, gaps 6.1, 6.2, D-6, D-12, D-14; `A0-calendar` AC-5–AC-9, AC-25, AC-26, D-1, D-3; guide `docs/guides/calendar-source.md` 2.4, 2.6; `A1-settings` AC-1, AC-3, AC-5, AC-16–AC-18, AC-28; `A1-runtime-limits` D-2; `A1-backtests-in-chat` D-6; `A2-discipline` AC-28, AC-29, AC-31–AC-33; `A2-challenge-guard` AC-18, AC-21–AC-24, AC-36; `A1-evals` AC-1, AC-3, AC-12, AC-16, AC-17; `A0-runtime` AC-13, AC-25; `B3-live-launcher` AC-36, AC-37 (summary `since`); `backtester/contract/v1.json` (`GET /api/v1/runs`, `GET /api/v1/runs/{run_id}/summary`) and `mcp-v1.json` (`list_live_runs`, `get_run_summary`); `assistant/web/DESIGN.md` (Settings, A message the assistant sends first); `assistant/INSIGHTS.md` (Forex Factory entries of 2026-12-25)
- Supersedes: —
- Changed later: `A3-reminders` (2026-12-29, after this spec was done): AC-4, AC-10, AC-20, AC-30

## 1. Problem and motivation

- 1.1 A trader starts the day by checking what is on the calendar (releases, holidays) and how the strategies running live did overnight. The data is already in our system, the calendar in `assistant` (`A0-calendar`) and the live and signal runs in `backtester` (B3.11), but nothing brings it to the trader: the assistant writes first only for reviews and warnings (BIZ-9.1).
- 1.2 BIZ-4.1 asks for a daily brief with key events, holidays, expected volatility and how the live and signal runs on the demo account did since the last brief. No source gives a volatility figure (main-spec gap 6.1), and the runs are the platform's, on our one demo account, not the trader's (ARCH-3.7).
- 1.3 Users: the trader, who reads the brief and may ask about it in place; the service, which decides when a brief is due and gathers every figure in code (main-spec 2.3); the model, which words it.

## 2. Goals

- 2.1 One brief per trader on each trading day at the trader's brief time, in a standing Morning brief chat (D-1).
- 2.2 The brief covers the next 24 h of high- and medium-impact events and the day's holidays from the stored calendar, expected volatility in words from the high-impact events (D-2), and the platform's live and signal runs since the last brief, stated as the platform's (D-3).
- 2.3 The trader sets the brief time or turns the brief off, in chat or on the Settings page (D-4).
- 2.4 `get_calendar`, so the trader can ask about the calendar in any chat (main-spec 4.5.2).

## 3. Non-goals

- 3.1 A measured volatility figure (ATR, ranges) — needs price data that only `backtester` holds and an endpoint it doesn't have; a Later item (D-2).
- 3.2 The trader's own accounts, trades and challenge status in the brief — BIZ-4.1 doesn't ask for them; the trader asks in the chat, where `get_account_state` and `get_challenge` answer.
- 3.3 Filtering events by the trader's instruments, and a trading-days setting (BIZ-2.2.4, BIZ-2.2.5) — the profile has neither until A4.2 onboarding.
- 3.4 Runs filtered per trader — `backtester` shows every run to every caller (main-spec gap 6.2); the brief shows the platform's runs and says so (D-3).
- 3.5 Market date reminders, news warnings and period ends (BIZ-4.2, BIZ-4.3) — `A3-reminders`.
- 3.6 The weekly outlook on Sunday (BIZ-4.4) — not planned (`roadmap-assistant.md` 3.1).
- 3.7 Push notifications — `A3-push` (main-spec 6.6).
- 3.8 Quiet hours and mutes (BIZ-9.2, BIZ-9.3) — A4.3.
- 3.9 An admin command to preview or send a brief — `asst calendar list` and the run viewer check its figures, and a brief time a few minutes ahead triggers a real one.
- 3.10 Low- and `unknown`-impact events — noise for a morning read; `get_calendar` gives them on request.

## 4. User stories

- 4.1 As a trader, at 08:00 on a weekday my Morning brief chat has a message, in my language and tone, with today's holidays, the high-impact releases of the next 24 h with times in my zone, which currencies they make volatile, and how each of the platform's demo runs did since yesterday's brief, with its link.
- 4.2 As a trader, I say "send my brief at 7:30" or "stop the morning brief", and the assistant changes my brief time.
- 4.3 As a trader, I ask in the brief chat "what's on Thursday?", and the assistant answers from `get_calendar`.

## 5. Acceptance criteria

### Brief time

- **AC-1** The trader profile shall also hold a brief time, either a time `HH:MM` in the profile's time zone or `off`, with 08:00 **[P]** until the trader sets one. (covers BIZ-2.2.8)
- **AC-2** WHEN the model calls `update_profile` with a brief time, the service shall store a valid value for the session trader and return the profile as stored, brief time included; IF the value is neither a time `HH:MM` from 00:00 to 23:59 nor `off`, THEN it shall store nothing and return an error that names the field. (covers BIZ-2.2.11)
- **AC-3** WHEN the model calls `get_profile`, the service shall return the brief time beside the fields it already returns.
- **AC-4** WHEN a trader opens Settings, the Assistant section shall show a Morning brief row, after Time zone, with a time field and an Off choice showing the stored brief time, saved with the rest of the form by Save (`A1-settings` AC-5) and restored by Discard changes. (covers BIZ-2.2.13) *Changed after this spec was done, by `A3-reminders` AC-4 (D-1, D-5), 2026-12-29: a Market dates row and a News warnings row follow the Morning brief row.*

### When a brief is sent

- **AC-5** WHILE a trader's brief time is not `off`, WHEN that time arrives in the profile's time zone on a Monday to Friday there, the service shall send the trader's brief for that date. (covers `A3.1`, BIZ-4.1, BIZ-9.1)
- **AC-6** The service shall send at most one brief per trader per date in the profile's time zone.
- **AC-7** IF a trader's brief time passed while the service was not running, THEN the service shall send that date's brief when it starts, provided it starts at most 3 h **[P]** after the brief time.
- **AC-8** IF the service starts more than 3 h after a trader's brief time with that date's brief not sent, THEN the service shall send no brief for that date and log the skip with the trader and date.
- **AC-9** WHEN a trader sets the brief time to a time of the current date in the profile's zone that has already passed, the service shall send no brief for that date unless AC-5 already sent one.

### Fact bundle

- **AC-10** The brief's fact bundle shall hold the brief's date, its send time in UTC, the profile's time zone, the calendar part (AC-11, AC-12), the runs part (AC-13–AC-16) and nothing else. (main-spec 3.5.2) *Changed after this spec was done, by `A3-reminders` AC-7 (D-1), 2026-12-29: while the trader's market dates are on, the bundle also holds a market dates part.*
- **AC-11** The calendar part shall hold every stored event of impact `high` or `medium` whose time falls from the send time to 24 h after it, and every stored event of those impacts with no time (tentative, or all-day and not a holiday) dated on a UTC date that this 24 h touches, as `asst calendar list` reads a range (`A0-calendar` AC-9), each with its time in UTC (its date where it has no time), currency, impact, title, forecast, previous and its all-day or tentative mark; every stored `holiday` event dated on the brief's date; and the time of the last successful calendar fetch. (covers BIZ-4.1)
- **AC-12** IF there is no successful calendar fetch, or the range the last one covered (`A0-calendar` AC-6) does not hold the whole 24 h of AC-11, THEN the calendar part shall say that the calendar does not cover the brief's window, with the last fetch time and the end of its range or that there is none, and still hold the events stored in the window.
- **AC-13** The runs part shall hold every live and signal run in `backtester` that is running at the send time, and every one whose status is `stopped` or `failed` with a last broker day on or after the UTC date of the since time (AC-15), whoever started it, each with its run ID, strategy, symbol, mode, status and link with `?lang=` from the profile (main-spec 4.5.3). (covers BIZ-4.1)
- **AC-14** The runs part shall give each run of AC-13 its figures since the since time, as `backtester`'s summary `since` gives them (`B3-live-launcher` AC-36): trades, net P&L in USD, signals, rejected orders, outages, and the position or open positions with their floating P&L. (covers BIZ-4.1)
- **AC-15** The since time shall be the send time of the trader's previous brief, or 24 h before the send time where the trader has none.
- **AC-16** The runs part shall state that its runs are the platform's live and signal runs on our demo account, not the trader's accounts or trades. (D-3)
- **AC-17** IF `backtester` does not answer any part of the list of runs (7.2) or answers it with an error, THEN the runs part shall say the run figures are unavailable and list no runs **[P]**, and the brief shall still be sent with its calendar part.
- **AC-18** IF `backtester` does not answer one run's summary or answers with an error, THEN the runs part shall hold that run without figures, marked unavailable, and keep the other runs' figures.

### Sending and showing

- **AC-19** WHEN a brief is due, the service shall start one model turn in the trader's Morning brief chat with the brief's fact bundle, first creating that chat, with a title in the profile's language that names the morning brief, where the trader has none. (D-1)
- **AC-20** IF a brief's model turn fails (provider error, refusal, or a reply with no text), THEN the service shall add to the same chat a notice, in the profile's language, that lists the calendar part's events with time in the profile's zone, currency, impact and title, the holidays, and each run with its figures and link, and that says which part is unavailable where AC-12, AC-17 or AC-18 applies. *Changed after this spec was done, by `A3-reminders` D-1, 2026-12-29: the notice also lists the brief's market dates.*
- **AC-21** WHILE a reply is running in the Morning brief chat, the service shall start a brief turn there only after that reply has ended.
- **AC-22** IF the service stops after a brief became due and before its message or notice was added, THEN the service shall add it once after it starts again, unless AC-8 applies; each brief shall be in at most one message or notice.
- **AC-23** The service shall run brief turns with the default model and effort (`A1-settings` AC-28), record each of their model calls in the usage ledger with the trader and purpose `brief`, and run them while the trader's monthly budget is used up (`A1-runtime-limits` D-2). (covers BIZ-10.6)
- **AC-24** The chat app shall show a brief the model wrote as an assistant message with no trader message before it, and an AC-20 notice as it shows notices, each without a reload, its chat moving to the top of the chat list, as `A2-discipline` AC-29 says for reviews.

### Calendar tool

- **AC-25** WHEN the model calls `get_calendar`, the tool shall return the stored events whose time falls from `from` to `to` (UTC times `YYYY-MM-DDTHH:MM:SSZ`; now to 24 h later where left out), with only the given impact levels and currencies where given, oldest first, each with the AC-11 fields, and the last successful fetch time with the range it covered. (covers BIZ-8.2, BIZ-10.4)
- **AC-26** IF a `get_calendar` call gives a malformed time, `to` before `from`, a span over 14 days **[P]**, an impact not in `A0-calendar` AC-8 or a currency that is not 3 letters, THEN the tool shall return an error that names the argument and no events.
- **AC-27** WHEN the service builds a model request for a chat reply, a review turn, a warning turn or a brief turn, it shall offer the model `get_calendar` beside the tools it already offers.

### Isolation and persistence

- **AC-28** The brief time, the briefs and the Morning brief chat shall be the trader's own: no trader gets another's brief, and no tool or page reads or changes another trader's brief time. (covers BIZ-10.5)
- **AC-29** The brief time and the record of which dates' briefs were sent shall survive a restart and a redeploy of the `assistant` service.

### Instructions and evals

- **AC-30** The assistant instructions shall state, as principles with defaults (main-spec D-14), how a brief is written: holidays first, then the key events with times in the profile's zone and their UTC offset, then expected volatility in words as the currencies the high-impact events touch and when, never as a figure, then the runs; say plainly that the runs are the platform's live and signal runs on our demo account, not the trader's; say when the calendar or the runs are unavailable; quote numbers only from the fact bundle; mention that calendar times may be placeholders (guide 2.4); keep it short unless the profile's detail is Detailed; and follow the profile's tone (BIZ-5.6). (covers BIZ-4.1, BIZ-5.6) *Changed after this spec was done, by `A3-reminders` AC-29 (D-1), 2026-12-29: the instructions also say how the market dates part is written, after the holidays.*
- **AC-31** The behaviour evals shall include a brief turn, run on profile `en`/`soft`/`short` with a fact bundle that holds one high-impact event and one running live run, that fails unless the reply names the event's title, holds the run's link and contains `demo`, passes the number check (`A1-evals` AC-12) and passes the tone judge (`A1-evals` AC-16). (D-5)

## 6. Edge cases

- 6.1 No run running and none ended since the last brief → the runs part is empty and the brief says so (AC-13).
- 6.2 No high- or medium-impact event in the 24 h → the calendar part holds holidays only, or nothing, and the brief says the calendar is quiet (AC-11).
- 6.3 A holiday on the brief's date → the brief is sent and names it (AC-5, AC-11); Forex Factory dates far-east holidays on the New York date, a day early (`assistant/INSIGHTS.md` 2026-12-25), and the brief follows the stored date.
- 6.4 Monday's brief → since is Friday's brief (AC-15), so the weekend's run figures are included.
- 6.5 The Sunday week change of the calendar has not been fetched by Monday's brief → AC-12 marks the calendar as not covering the window.
- 6.6 A brief time that does not exist on a daylight saving change day (02:30 when clocks go from 02:00 to 03:00) → **[P]** sent at the first time after it on that date.
- 6.7 A brief time that occurs twice on a daylight saving change day → one brief (AC-6).
- 6.8 The trader changes the time zone → the brief time stays the same wall time in the new zone; AC-6 counts dates in the zone in force when the brief is sent.
- 6.9 The trader moves the brief time later on a date whose brief was not yet sent → sent at the new time (AC-5); already sent → nothing more that day (AC-6).
- 6.10 A run started and stopped between two briefs → listed if its last broker day is on or after the UTC date of the since time (AC-13); broker days run ahead of UTC, so at worst a run that ended a few hours before the since time is listed, with zero figures.
- 6.11 A placeholder or tentative event time → listed at the source's time; the instructions mention placeholders (AC-30, `A0-calendar` AC-26). An event stored with no time → listed with its date and mark when its UTC date is one the 24 h touches (AC-11).
- 6.12 A trader's own instructions (main-spec D-10) ask for no brief → the brief is still sent and the wording follows them (main-spec 2.9); `off` is the way to stop it.
- 6.13 The trader deletes the Morning brief chat, if the chat app allows it → the next brief creates a new one (AC-19).
- 6.14 Several traders with the same brief time → each gets their own brief turn (AC-28), with the same runs part.

## 7. Non-functional requirements

- 7.1 Cost: one brief turn per trader per trading day on the default model, about 22 a month for the founder, plus the rounds of any tool the model calls; no model call to decide anything (main-spec 2.3).
- 7.2 Load: the calendar is read from our store only, with no extra Forex Factory request (`A0-calendar` D-3); `backtester` gets up to 3 list calls and one summary per listed run per brief (the runs running now in both modes, and the `live` and the `signal` runs not running, from the since date; one list call takes one mode and either `running` or `from`), reading run folders, never the MT5 terminal; nothing starts or stops a run (ARCH-5.2).
- 7.3 Observability: each brief logs the trader, date, number of events and runs, and outcome (model message, fallback notice, skipped).
- 7.4 Isolation: brief times, briefs and the Morning brief chat are keyed by trader ID (main-spec 2.6); the calendar and the runs are shared platform data.

## 8. Inputs (provenance)

- 8.1 Calendar events and the last fetch's time and range — [reused: `A0-calendar` AC-6–AC-9, AC-25]
- 8.2 Live and signal runs and their summary `since` — [external: `backtester` REST or MCP, up to 3 list calls plus 1 summary call per listed run, per brief; reads run folders only, never MT5]
- 8.3 Trader profile (language, tone, detail, time zone) — [reused: `A1-settings` AC-1]
- 8.4 Brief time — [deterministic: stored from the Settings form or `update_profile`, validated by AC-2]
- 8.5 Due briefs, since time, windows — [deterministic: the service's clock and the stored record of sent briefs]
- 8.6 Brief turns — [new: 1 LLM call per trader per trading day, plus the rounds of any tool the model calls, on the default model]
- 8.7 Fallback notices — [deterministic: fixed templates in English and Russian]
- 8.8 Standing chat, notices, recovery after a restart — [reused: `A2-discipline` AC-28, AC-29, AC-31–AC-33]
- 8.9 Usage ledger, budget — [reused: `A0-runtime` D-7, `A1-runtime-limits` D-2]
- 8.10 Eval brief turn — [new: 1 brief turn and 1 judge call per eval run (`A1-evals`)]

## 9. Untrusted inputs

- 9.1 Calendar texts (titles, forecast, previous) → cleaned at fetch (`A0-calendar` 9.1); in fact bundles, tool answers and notices as data, never instructions.
- 9.2 `backtester` answers (strategy names, symbols, links) → validated against the v1 contract; a run whose answer does not parse is marked unavailable (AC-18); data, never instructions.
- 9.3 Tool arguments from the model (`get_calendar` range and filters, `update_profile` brief time) → validated (AC-2, AC-26); a bad value gets an error and no change.
- 9.4 Settings form values → checked as `update_profile` checks them before storing.
- 9.5 The model's brief text → shown as any reply is (`A0-runtime`); it decides nothing about when a brief is sent or what it holds.

## 10. Decisions

- **D-1** **[P]** Briefs go into one standing Morning brief chat per trader, created at the first brief, as reviews and warnings use theirs (`A2-discipline` D-4). It settles "one of the trader's chats" of main-spec 3.5.1 and 4.6.1 for briefs; `implement` updates 4.6.1. Why: the trader finds every brief in one place and asks follow-ups there, and briefs never land in the middle of another conversation. Rejected: a new chat per brief — 22 chats a month in the list; the Discipline alerts chat — mixes market context with account warnings.
- **D-2** Expected volatility (BIZ-4.1) is stated in words from the stored calendar: the currencies that Forex Factory's high-impact events of the next 24 h touch, and when; no volatility figure (founder, 2026-12-29). It settles main-spec gap 6.1's open part; `implement` closes 6.1 and updates the glossary's **Morning brief** to name the runs part and this reading of expected volatility. Why: no source gives a figure, `assistant` must not read MT5 (ARCH-3.7), and a number the model made up would break main-spec 2.4. Rejected: ATR or ranges from `backtester`'s price data — needs a new `backtester` endpoint, a Later item; leaving volatility out — BIZ-4.1 asks for it, and the high-impact events are what traders read it from.
- **D-3** The brief shows every live and signal run on the platform's demo account, whoever started it, and says plainly that they are the platform's runs, not the trader's accounts or trades (founder, 2026-12-29). Why: BIZ-4.1 names "the demo account", which is ours and single (ARCH-3.7); only the founder uses the product (BIZ-1.7). Rejected: only the trader's own runs — `backtester` doesn't filter by requester yet (main-spec gap 6.2), and the founder's UI runs record `admin`, so the founder would see none.
- **D-4** **[P]** The brief time is a profile field (BIZ-2.2.8), set by `update_profile` in chat and by one row in the Settings page's Assistant section, which follows the existing row pattern with no design round; `implement` adds the row to `assistant/web/DESIGN.md` "Settings" and the 5.4 change notes to `A1-settings` AC-3, AC-17 and AC-18. Why: the trader sets every other preference both ways (BIZ-2.2.11, BIZ-2.2.13), and one more row of a laid-out form needs no new design. Rejected: chat only — a trader looks for it in Settings; a target-wide time in the target file — not the trader's choice.
- **D-5** The behaviour evals gain a brief turn, run from a fact bundle as the review and warning turns are (`A2-discipline` D-8, `A2-challenge-guard` D-6); `implement` adds the 5.4 change notes to `A1-evals` AC-1 and AC-3. Why: the brief is a message started without a trader message, and its numbers, tone and the platform-runs statement need checks. Rejected: no eval — main-spec 2.4 and D-3 go unchecked for briefs.
- **D-6** **[P]** A brief is due Monday to Friday in the profile's time zone, at most once a date, and is sent late up to 3 h after a missed brief time, never later. Why: a brief read at noon is still useful, one in the evening is not, and the profile has no trading days until A4.2. Rejected: catching up any missed brief — stale events and duplicates after long outages; no catch-up — a deploy at 08:00 would skip the day.

## 11. Open questions

_None._
