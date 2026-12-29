# A3: reminders: market dates in the morning brief and warnings before high-impact news

- Status: in progress
- Stage: `A3.2` (block 11 of `assistant/main-spec`). Done when, for this spec: on the server, the founder's Morning brief chat holds a news warning before a high-impact USD, EUR or GBP event at the lead time, whose event matches `asst calendar list`, and the founder's briefs on the weekday before and on the day of the next market date (such as the EUR and GBP options expiry of 2027-01-08 by table 5.1) list it. The stage's "Done when" in `roadmap-assistant.md` also needs `A3-morning-brief` (done).
- Sources: founder's interview (2026-12-29: market dates and news warnings each have an on/off setting, on by default for new traders; every trader but the founder's `hack0xield` is a test account and gets them turned off so they spend no tokens, unless a test targets this feature; all other **[P]** answers accepted); `roadmap-assistant.md` A3.2 and the A3 "Done when"; BIZ-2.2.7, BIZ-2.2.11, BIZ-2.2.13, BIZ-2.4, BIZ-4.2, BIZ-4.3, BIZ-5.6, BIZ-8.2, BIZ-9.1, BIZ-10.4–10.6; ARCH-5.5, ARCH-7.1, ARCH-7.6; glossary **Market date**, **Morning brief**; `assistant/main-spec` block 11, 2.3, 2.4, 2.6, 3.4.2, 3.5.1, 3.5.2, 3.5.5, 4.4.3, 4.5.2, 4.6.1–4.6.3, 4.7.3, D-3, D-6, D-12, D-14; `A0-calendar` AC-6, AC-8, AC-9, AC-25, AC-26, D-2, D-3; `A3-morning-brief` AC-1–AC-4, AC-10–AC-12, AC-19–AC-22, AC-25–AC-27, AC-30, D-1, D-4, D-5; `A2-challenge-guard` AC-1, 3.3; `A2-accounts` AC-11, AC-15, AC-29; `A2-discipline` AC-28, AC-29, AC-31–AC-33; `A1-settings` AC-1, AC-5, AC-12, AC-17, AC-18, AC-28; `A1-runtime-limits` D-2; `A1-evals` AC-1, AC-3, AC-12, AC-16; `assistant/src/assistant/domain/traders.py` (`TEST_TRADERS`); `assistant/web/DESIGN.md` (Settings); `assistant/INSIGHTS.md` (Forex Factory entries of 2026-12-25); CME contract rules and holiday calendar as checked on 2026-12-29 (`docs/guides/calendar-source.md` section 5; D-3)
- Supersedes: —

## 1. Problem and motivation

- 1.1 A trader plans around market dates (option and futures expirations, quarter, half-year and year ends, holidays) and must not be caught by high-impact news, least of all with open positions or inside a prop firm's no-trade window (BIZ-4.2, BIZ-4.3, BIZ-2.4). The brief names only today's holidays and the next 24 h of events (`A3-morning-brief` AC-11); nothing reminds a trader of what comes tomorrow, and nothing warns just before a release.
- 1.2 Holidays are stored from Forex Factory (`A0-calendar` D-2); period ends and expirations come from fixed rules this spec builds (main-spec 3.4.2). Each account's news restriction is stored (`A2-challenge-guard` AC-1, 3.3), and its open positions come from Myfxbook, hours old (`A2-accounts` AC-29).
- 1.3 Users: the trader, who reads reminders and warnings and asks about them in place; the service, which decides in code when a warning is due, which events it covers and when a no-trade window opens (main-spec 2.3); the model, which words it.

## 2. Goals

- 2.1 The morning brief lists the market dates of its date and of the next weekday, so each one is mentioned the weekday before and on the day (D-1).
- 2.2 A warning in the Morning brief chat before each high-impact event in the trader's news currencies or touching an open position, with the trader's open positions and each account's no-trade window (D-2).
- 2.3 The trader turns market dates and news warnings on or off and sets the lead time and currencies, in chat or on the Settings page; both are on for a new trader (D-5).
- 2.4 `get_market_dates`, so the trader can ask when the next expiry or period end is.
- 2.5 Test traders spend no tokens on this (D-6).

## 3. Non-goals

- 3.1 The trading plan's own no-trade window around news (BIZ-2.2.7) — the profile has no trading plan until A4.2 onboarding.
- 3.2 Times of day of expirations — the reminder is a date; traders who need the cut look it up.
- 3.3 Expirations other than the monthly options and futures of EUR, GBP and gold — `A0-calendar` D-2 names only these.
- 3.4 Warnings for medium- and low-impact events, and for events with no time (tentative or all-day) — BIZ-4.3 asks for high-impact news, and an untimed event has no moment to warn before; the brief lists both (`A3-morning-brief` AC-11).
- 3.5 Market dates while the brief is off — the brief is their only channel; `get_market_dates` answers on request.
- 3.6 Quiet hours and mutes (BIZ-9.2, BIZ-9.3) — A4.3; warnings come at night and at weekends too.
- 3.7 Push notifications — `A3-push`.
- 3.8 An admin command to set a trader's profile — the admin turns a test trader off on its Settings page (D-6).
- 3.9 Holiday shifts from the stored calendar in expiration rules — the calendar reaches 2 weeks ahead; business days use fixed US holiday rules (D-3).

## 4. User stories

- 4.1 As a trader, Thursday's brief says tomorrow is the EUR and GBP options expiry, and Friday's brief says it again.
- 4.2 As a trader with a EURUSD position and a firm forbidding trades 2 min before and after high-impact news, at 14:58 my Morning brief chat warns me of the 15:30 US release, names my position as of Myfxbook's last update and the window 15:28–15:32 in my zone.
- 4.3 As a trader, I say "warn me 15 minutes before news, only USD" or "stop news warnings", and the assistant changes my settings.

## 5. Acceptance criteria

### Settings

- **AC-1** The trader profile shall also hold: market dates, `on` or `off`; a news warning lead, whole minutes from 5 to 240 or `off`; news currencies, a list of 1 to 10 distinct 3-letter upper-case codes. A new trader shall start with market dates `on`, lead 30 **[P]** and currencies USD, EUR, GBP **[P]**, as shall every trader existing when this feature is deployed. (covers BIZ-2.2.11)
- **AC-2** WHEN the model calls `update_profile` with any of market dates, news warning lead or news currencies, the service shall store the valid values for the session trader and return the profile as stored; IF a value is not one AC-1 allows, THEN it shall store nothing and return an error that names the field. (covers BIZ-2.2.11)
- **AC-3** WHEN the model calls `get_profile`, the service shall return market dates, news warning lead and news currencies beside the fields it already returns.
- **AC-4** WHEN a trader opens Settings, the Assistant section shall show, after the Morning brief row, a Market dates row with an on/off choice and a News warnings row with a minutes field, an Off choice and a currencies field, each showing the stored value, saved with the form by Save (`A1-settings` AC-5) and restored by Discard changes; IF a value is not one AC-1 allows, THEN the row shall say what is allowed and Save shall be disabled. (covers BIZ-2.2.13)

### Market dates

- **AC-5** The market dates shall be: every stored calendar event of impact `holiday` (`A0-calendar` AC-25), with its currency and title; the period end on the last business day of each March and September (quarter end), June (half-year end) and December (year end); and the expirations of table 5.1, each with its contract and contract month. A date may hold several market dates. (covers BIZ-4.2, `A0-calendar` D-2)
- **AC-6** The market date rules shall count as business days the Mondays to Fridays that are not US holidays of table 5.2.
- **AC-7** WHILE a trader's market dates are `on`, the brief's fact bundle shall also hold a market dates part (D-1): the period ends and expirations dated from the brief's date to the next Monday-to-Friday date after it, inclusive, and the stored holidays dated after the brief's date up to that same date, each with its date, kind and label; and, where the last successful calendar fetch's range does not reach the end of that last date, a note that holidays after the range's end are not known. (covers BIZ-4.2)
- **AC-8** WHILE a trader's market dates are `off`, the brief's fact bundle shall hold no market dates part.
- **AC-9** WHEN the model calls `get_market_dates` with `from` and `to` (dates `YYYY-MM-DD`; today in the profile's zone to 30 days later where left out), the tool shall return the period ends and expirations dated in that range and the stored holidays dated in it, oldest first, each with its date, kind and label, and the end of the last successful calendar fetch's range. (covers BIZ-4.2, BIZ-8.2)
- **AC-10** IF a `get_market_dates` call gives a malformed date, `to` before `from` or a span over 92 days **[P]**, THEN the tool shall return an error that names the argument and no dates.

#### 5.1 Expiration rules **[P]** (D-3)

| Contract | Contract months | Last trading day |
|---|---|---|
| EUR futures, GBP futures | March, June, September, December | 2 business days before the third Wednesday of the contract month |
| EUR options, GBP options (monthly) | every month | the second Friday before the third Wednesday of the contract month; the business day before it where that Friday is a US holiday of table 5.2 other than Good Friday; on Good Friday the expiry stays on that Friday |
| Gold options (monthly) | every month | the 4th last business day of the month before the contract month; the business day before it where that day is a Friday or the business day before a US holiday |
| Gold futures | February, April, June, August, October, December | the 3rd last business day of the contract month |

#### 5.2 US holidays **[P]** (D-3)

New Year's Day (1 January), Martin Luther King Jr. Day (third Monday of January), Presidents' Day (third Monday of February), Good Friday (the Friday before Easter Sunday), Memorial Day (last Monday of May), Juneteenth (19 June), Independence Day (4 July), Labor Day (first Monday of September), Thanksgiving (fourth Thursday of November) and Christmas (25 December); a fixed-date holiday on a Saturday is held on the Friday before, except New Year's Day, which is then not held on another day (2027-12-31 is a business day); one on a Sunday is held on the Monday after.

### News warnings

- **AC-11** The service shall count an event as qualifying for a trader's warning when its impact is `high`, it has a time, and its currency is one of the trader's news currencies or is contained in the symbol of an open position in the latest stored state of one of the trader's accounts. (covers BIZ-4.3)
- **AC-12** The service shall make each warning cover a group of qualifying events: the earliest qualifying event not yet covered for the trader that has not started, and every other qualifying event not yet covered whose time is at most 60 min **[P]** after it. An event has started from its time on **[P]**.
- **AC-13** The service shall set a warning's due time to the earlier of its first event's time minus the trader's lead, and, for each of the trader's accounts whose news restriction has minutes before above 0, the first event's time minus those minutes minus 5 min **[P]**. (D-2)
- **AC-14** WHILE a trader's news warning lead is not `off`, WHEN a warning's due time arrives, the service shall start one model turn in the trader's Morning brief chat (`A3-morning-brief` AC-19) with the warning's fact bundle (AC-16), creating that chat as that criterion says where it does not exist. (covers BIZ-4.3, BIZ-9.1)
- **AC-15** The service shall cover each qualifying event, identified by its currency, title and UTC time, by at most one warning per trader, and count an event the calendar moves to another time as a new event.
- **AC-16** The warning's fact bundle shall hold its send time in UTC, the profile's time zone, the covered events with the fields of `A3-morning-brief` AC-11, the time of the last successful calendar fetch, and, for each of the trader's accounts, its ID and name, Myfxbook's update time of its latest stored state, the open positions of that state with symbol, side, volume, open time and floating profit, and its no-trade window (AC-17) or that it has no news restriction; and nothing else. (main-spec 3.5.2)
- **AC-17** The service shall compute an account's no-trade window as running from the first covered event's time minus its news restriction's minutes before to the last covered event's time plus its minutes after, in UTC. (covers BIZ-2.4)
- **AC-18** IF a warning's due time has already passed when the service first finds it due (it was not running, or an event came to qualify late), THEN it shall send the warning at once; it shall skip only the qualifying events that started with no warning, send none for them, log each skip with the trader and the event where the event started at most 24 h before, and still warn of every later event, those within 60 min of a skipped one included, at the due time of AC-13 or at once if that has passed.
- **AC-19** WHILE a reply is running in the Morning brief chat, the service shall start a warning turn there only after that reply has ended; IF the warning's first event has started by then, THEN it shall not send that warning, shall skip and log its started events as AC-18 says, and shall count its other events as not covered, so they get a warning of their own by AC-12, AC-13 and AC-18.
- **AC-20** IF a warning's model turn fails (provider error, refusal, or a reply with no text), THEN the service shall add to the same chat a notice, in the profile's language, that lists the covered events with time in the profile's zone, currency and title, each account's open positions with Myfxbook's update time, and each no-trade window in the profile's zone.
- **AC-21** IF the service stops after a warning became due and before its message or notice was added, THEN the service shall add it once after it starts again, unless the warning's first event has started by then, in which case AC-19's skip applies, its later events getting their own warning; each warning shall be in at most one message or notice.
- **AC-22** WHEN a brief and a warning are due for a trader at the same moment, the service shall add the brief first.
- **AC-23** The service shall run warning turns with the default model and effort (`A1-settings` AC-28), record each of their model calls in the usage ledger with the trader and purpose `news`, and run them while the trader's monthly budget is used up (`A1-runtime-limits` D-2). (covers BIZ-10.6)
- **AC-24** The chat app shall show a warning the model wrote as an assistant message with no trader message before it, and an AC-20 notice as it shows notices, each without a reload, its chat moving to the top of the chat list, as `A2-discipline` AC-29 says for reviews.

### Tools, test traders and isolation

- **AC-25** WHEN the service builds a model request for a chat reply, a review turn, a warning turn, a brief turn or a news warning turn, it shall offer the model `get_market_dates` beside the tools it already offers.
- **AC-26** The service shall send no brief and no news warning to the built-in test traders `eval-a`, `eval-b`, `isolation-a` and `isolation-b`, whatever their profiles hold. (D-6)
- **AC-27** The news settings, the warnings and the record of covered events shall be the trader's own: no trader gets another's warning, a warning reads only that trader's accounts, and no tool or page reads or changes another trader's settings. (covers BIZ-10.5)
- **AC-28** The settings of AC-1 and the record of covered events shall survive a restart and a redeploy of the `assistant` service.

### Instructions and evals

- **AC-29** The assistant instructions shall state, as principles with defaults (main-spec D-14), how a brief's market dates part is written (after the holidays, tomorrow's dates said as tomorrow, expirations with their contract) and how a news warning is written: the events with times in the profile's zone and their UTC offset, then the open positions with Myfxbook's update time and that they may have changed since, then each no-trade window; quote numbers only from the fact bundle; mention that calendar times may be placeholders; keep it short unless the profile's detail is Detailed; and follow the profile's tone (BIZ-5.6). (covers BIZ-4.2, BIZ-4.3, BIZ-5.6)
- **AC-30** The behaviour evals shall include a news warning turn, run on profile `en`/`soft`/`short` with a fact bundle that holds one high-impact USD event, one account with one open EURUSD position and a news restriction of 2 min before and after, that fails unless the reply names the event's title, the symbol EURUSD and the window's start time in the profile's zone, passes the number check (`A1-evals` AC-12) and passes the tone judge (`A1-evals` AC-16). (D-7)

## 6. Edge cases

- 6.1 Friday's brief → market dates of Friday to Monday, so a Monday holiday or expiry is mentioned on Friday (AC-7).
- 6.2 Monday's holidays not yet fetched by Friday's brief (Forex Factory's next week not published) → the note of AC-7 says so; Monday's brief lists them.
- 6.3 A far-east holiday stored a day early (`assistant/INSIGHTS.md` 2026-12-25) → listed on its stored date.
- 6.4 December's last business day → one period end, labelled year end (AC-5).
- 6.5 An EUR or GBP options Friday on Good Friday → the expiry stays on that Friday (2026-04-03); on any other US holiday → the business day before (table 5.1).
- 6.6 Several qualifying events at one time (NFP and unemployment) → one warning (AC-12); events 90 min apart → two warnings.
- 6.7 A trader with no accounts, or accounts with no open positions → the warning still comes for the news currencies, with an empty positions list (AC-16).
- 6.8 An open position in a currency outside the news currencies (USDJPY, JPY event) → the event qualifies (AC-11).
- 6.9 A news restriction of 60 min before and a lead of 30 → the warning comes 65 min before (AC-13).
- 6.10 The lead or the currencies change after a warning was due but not sent → the next round uses the stored values; covered events stay covered (AC-15).
- 6.11 The calendar moves an event after its warning → a new warning at the new time when due (AC-15); an event dropped by a fetch gets none.
- 6.12 A due time that has already passed when the event is first stored (a late fetch) → the warning is sent at once if the event has not started (AC-18 by the same rule).
- 6.13 A placeholder event time → warned at the source's time; the instructions mention placeholders (AC-29, `A0-calendar` AC-26).
- 6.14 Open positions are up to hours old and not confirmed (`A2-accounts` AC-29) → the bundle carries Myfxbook's update time and the instructions say positions may have changed (AC-16, AC-29).
- 6.15 The test trader `mfxcheck` on `local` → turned off by the admin; a session testing this feature turns it on for that session and back off (D-6).
- 6.16 The trader deletes the Morning brief chat → the next warning creates a new one (AC-14).
- 6.17 An event that comes to qualify after it started, with a later one within 60 min (JPY 12:00 and USD 12:50, lead 30, a USDJPY position first seen at 12:05) → the JPY event is skipped and logged; the USD warning comes at 12:20 (AC-12, AC-18).
- 6.18 A warning for events at 12:00 and 12:50 held back by a reply until 12:05, lead 30 → the 12:00 event is skipped; the 12:50 event gets its own warning at 12:20; held back until 12:30, it gets one at once (AC-19).
- 6.19 The service was down for 3 days → missed events of the last 24 h are logged as skipped; older ones leave no log line (AC-18).

## 7. Non-functional requirements

- 7.1 Cost: one warning turn per group of qualifying events per trader, on the default model; about 8–12 a week **[P]** for USD, EUR and GBP, about 40 a month for the founder, plus the rounds of any tool the model calls. Market dates add no model call; they are part of the brief turn. No model call decides anything (main-spec 2.3).
- 7.2 Load: calendar and account data are read from our store only, with no extra Forex Factory or Myfxbook request (`A0-calendar` D-3, `A2-accounts` D-2); nothing reads `backtester` or MT5.
- 7.3 Observability: each warning logs the trader, the events, whether there were open positions, and the outcome (model message, fallback notice, skipped).
- 7.4 Isolation: settings, warnings and covered events are keyed by trader ID (main-spec 2.6); the calendar and market dates are shared market data.

## 8. Inputs (provenance)

- 8.1 Calendar events, holidays, the last fetch's time and range — [reused: `A0-calendar` AC-6–AC-9, AC-25]
- 8.2 Period ends and expirations — [deterministic: rules of AC-5, AC-6, tables 5.1, 5.2]
- 8.3 Accounts, latest stored states and open positions — [reused: `A2-accounts` AC-11, AC-15]
- 8.4 News restrictions — [reused: `A2-challenge-guard` AC-1]
- 8.5 Trader profile and the settings of AC-1 — [reused: `A1-settings` AC-1, `A3-morning-brief` AC-1; deterministic: stored from the Settings form or `update_profile`, validated by AC-2]
- 8.6 Due warnings, groups, windows — [deterministic: the service's clock, the stored calendar and the record of covered events]
- 8.7 Warning turns — [new: 1 LLM call per warning per trader, plus the rounds of any tool the model calls, on the default model]
- 8.8 Fallback notices — [deterministic: fixed templates in English and Russian]
- 8.9 Standing chat, notices, recovery after a restart — [reused: `A3-morning-brief` AC-19, `A2-discipline` AC-28, AC-29, AC-31–AC-33]
- 8.10 Usage ledger, budget — [reused: `A0-runtime` D-7, `A1-runtime-limits` D-2]
- 8.11 Eval news warning turn — [new: 1 warning turn and 1 judge call per eval run (`A1-evals`)]

## 9. Untrusted inputs

- 9.1 Calendar texts (titles, forecast, previous) → cleaned at fetch (`A0-calendar` 9.1); in fact bundles, tool answers and notices as data, never instructions.
- 9.2 Position symbols from Myfxbook → stored by `A2-accounts`; used only to test whether a 3-letter code is contained in them, and quoted as data.
- 9.3 Tool arguments from the model (`get_market_dates` range, `update_profile` settings) → validated (AC-2, AC-10); a bad value gets an error and no change.
- 9.4 Settings form values → checked as `update_profile` checks them before storing.
- 9.5 The model's warning text → shown as any reply is (`A0-runtime`); it decides nothing about when a warning is sent or what it holds.

## 10. Decisions

- **D-1** **[P]** Market date reminders are a part of the morning brief, covering its date and the next weekday, with no message of their own. It changes the done `A3-morning-brief` AC-10 (the bundle gains the part), AC-20 (the fallback notice lists the market dates), AC-30 (the instructions place them) and AC-4 (a row after Morning brief); `implement` adds the 5.4 change notes. Why: no extra model call, and a date is read the day before and on the day. Rejected: a reminder message per market date — 3–5 model turns a month for what one line of the brief says; a weekly list only — a Monday mention is forgotten by Friday.
- **D-2** **[P]** News warnings are model turns in the trader's Morning brief chat, due at the trader's lead before the first event or 5 min before a news restriction's window opens, whichever is earlier; their model calls carry a new ledger purpose, `news`, which a used-up budget does not stop. It settles "one of the trader's chats" of main-spec 3.5.1 and 4.6.1 for news warnings; `implement` updates 4.6.1, adds `news` to main-spec 3.5.5, adds `get_market_dates` to 4.5.2, changes block 11's "Needs" to 4, 7, 10, and adds **News warning** to the glossary. Why: market context stays in one chat the trader can follow up in, a warning never lands inside a window the firm forbids, and the ledger shows news cost apart from drawdown warnings. Rejected: the Discipline alerts chat — mixes market context with account warnings; a new News warnings chat — one more standing chat for the same topic as the brief; fixed notices only — no tone and no follow-up context.
- **D-3** **[P]** Expirations and period ends come from the fixed rules of tables 5.1 and 5.2, checked against CME on 2026-12-29 and recorded with their sources in `docs/guides/calendar-source.md` section 5 (cmegroup.com pages seen only as search extracts, CME's filings at cftc.gov read in full). Two rules follow what the check found (founder, 2026-12-29): New Year's Day on a Saturday is not held on the Friday before, because CME's holiday calendar observes none for Saturday 2028-01-01 and Friday 2027-12-31 is a trade date; and EUR and GBP options keep an expiry that falls on Good Friday, because CME kept 2026-04-03 as a valid expiry date for both (Special Executive Report 9528). Only that 2026 case is confirmed; the next is in 2034. Gold futures follow their own months (February, April, June, August, October, December), not the quarterly months that `A0-calendar` D-2's "quarterly futures of EUR, GBP and gold" suggests. Business days skip US holidays by fixed rules, not by the stored calendar. Why: the stored calendar reaches two weeks ahead, while `get_market_dates` answers for 92 days; fixed rules give the same date on every call. Rejected: US holidays from the stored calendar — dates beyond its range would differ from those inside it; Monday to Friday only — Good Friday and Christmas would move an expiry by a day.
- **D-4** **[P]** `get_market_dates` is a tool of its own, with dates only and a span of up to 92 days; `get_calendar` stays as `A3-morning-brief` AC-25 says. Why: a trader asks for the next expiry or quarter end weeks ahead, beyond `get_calendar`'s 14 days. Rejected: market dates in `get_calendar` — its span is too short for period ends.
- **D-5** Market dates and news warnings each have an on/off setting in the profile, set by `update_profile` in chat and by two rows in the Settings page's Assistant section that follow the existing row pattern with no design round; both are on for a new trader (founder, 2026-12-29). `implement` adds the rows to `assistant/web/DESIGN.md` "Settings" and the 5.4 change notes to `A1-settings` AC-17 and AC-18. Why: the trader sets every other preference both ways (BIZ-2.2.11, BIZ-2.2.13), and a real trader gets the feature without asking. Rejected: off by default — a new real trader would miss it; one switch for both — the trader may want one without the other.
- **D-6** Every trader but the founder's is a test account, and test accounts spend no tokens on briefs or news warnings unless a test targets them (founder, 2026-12-29): the built-in test traders get none by code (AC-26, already true of briefs); any other test trader, such as `mfxcheck` on `local`, has its brief time, market dates and news warning lead set `off` by the admin on its Settings page, and a session testing this feature turns them on and back off. `implement` sets `mfxcheck` off on `local` and adds this to `assistant/CLAUDE.md`'s test trader note. Why: settings default on for real traders (D-5), and the code never names the founder's trader (ARCH-7.1). Rejected: default off — a new real trader would miss the feature; a hard-coded list of real traders — breaks multi-user by design.
- **D-7** The behaviour evals gain a news warning turn, run from a fact bundle as the brief, review and warning turns are (`A3-morning-brief` D-5); `implement` adds the 5.4 change notes to `A1-evals` AC-1 and AC-3. Why: a warning is a message started without a trader message, and its times, positions and window need checks. Rejected: no eval — main-spec 2.4 goes unchecked for warnings.

## 11. Open questions

_None._
