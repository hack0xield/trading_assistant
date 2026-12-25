# A0: economic calendar: pick a free source, fetch it daily and store it in `assistant`

- Status: in progress
- Stage: `A0.5`
- Sources: founder's interview (2026-12-25); `roadmap-assistant.md` A0.5, A3.1, A3.2; BIZ-2.2.7, BIZ-2.4, BIZ-4.1–4.3, BIZ-10.4; ARCH-5.5, ARCH-7.6; `assistant/main-spec` block 4, 2.4, 2.6, 3.4.1, 3.4.2, 4.3.1, 4.8.1, 4.8.2, D-5, D-8, 7.4; `B1-reference-data` D-1 (no economic calendar in `backtester`); `A0-skeleton` AC-23, AC-24, AC-28–AC-30, AC-33 (`status.sh`, `asst.sh`, target files, backup); `B0-data-sources` D-3, D-4 (spike pattern); Forex Factory forum thread on the feed's limits, financecalendar.com API page, MQL5 calendar docs, Forex Factory's `ff_calendar_thisweek.json` and `ff_calendar_nextweek.json` (read 2026-12-25)
- Supersedes: —

## 1. Problem and motivation

- 1.1 The morning brief, market date reminders and news warnings (BIZ-4.1–4.3), and the news windows of a trader's plan and of prop firm rules (BIZ-2.2.7, BIZ-2.4), need the economic calendar: when high-impact releases come, for which currency, and which days are holidays. `assistant` owns it (ARCH-5.5); `backtester` holds none (`B1-reference-data` D-1), and the Python `MetaTrader5` package exposes no calendar.
- 1.2 No source is chosen yet (`assistant/main-spec` 7.4). It must be free for now, like the account source, and fetched without touching our single MT5 terminal.
- 1.3 The user is the admin (the founder), who checks what is stored. Traders see the calendar only through the A3 brief, reminders and warnings, which build on what this block stores.

## 2. Goals

- 2.1 Choose a free calendar source by the rule of D-1, and record the comparison in a guide, `docs/guides/calendar-source.md`.
- 2.2 Fetch the source's events once a day into `assistant`'s store, so A3 reads them without a request to the source.
- 2.3 `asst calendar fetch` and `asst calendar list` *(new commands)* to fetch now and to see what is stored (D-4).
- 2.4 The last successful fetch in `GET /api/health` and `./status.sh` (`assistant/main-spec` 4.8.1).
- 2.5 Decide where market dates come from (`assistant/main-spec` 3.4.2): D-2.

## 3. Non-goals

- 3.1 `A3.1`, `A3.2`: the morning brief, market date reminders, news warnings and the `get_calendar` tool — they belong to `A3-morning-brief` and `A3-reminders` (`assistant/main-spec` blocks 10, 11), which read what this block stores.
- 3.2 News windows around events (BIZ-2.2.7, `assistant/main-spec` `domain/context`) — computed by the blocks that use them (`A2-discipline`, `A3-reminders`).
- 3.3 Rules for quarter, half-year and year ends and for option and futures expirations — `A3-reminders` builds them (D-2); this block stores only the holidays the source gives.
- 3.4 Actual values of releases — a daily fetch would give them hours late; the brief needs forecast and previous only.
- 3.5 Paid sources (Trading Economics, Benzinga, Financial Modeling Prep, Finnhub, Apify scrapers) — not free; one line each in the guide (AC-22).
- 3.6 The MQL5 calendar through our MT5 terminal — it needs an EA in the single shared terminal and `backtester` to serve the result, against ARCH-5.5 and the terminal's load rule (D-1); one line in the guide.
- 3.7 Past events for backtests — a strategy that needs them imports an `events` dataset into `backtester` (`B1-reference-data` D-1).
- 3.8 Per-trader calendars, filters or time zones in storage — the calendar is market data shared by every trader (D-3); filtering by the trader's profile is A3's.
- 3.9 A source setting, a second source in code, or a `CalendarSource` port — one source is built, the one D-1 picks; a port waits for a second source (ARCH-4.3, `assistant/main-spec` 4.1.2).

## 4. User stories

- 4.1 As the admin, after a deploy I run `./asst.sh server calendar list --impact high`, so that I see this week's high-impact events in my time zone as the assistant will use them.
- 4.2 As the admin, I run `./status.sh server` and see when the calendar was last fetched, so that I notice a source that stopped answering.

## 5. Acceptance criteria

### Source

- **AC-1** The guide `docs/guides/calendar-source.md` shall have a comparison table with one column each for the Forex Factory weekly feed and financecalendar.com, and one row each for: price, and what is free; fields given (time, currency, impact, title, forecast, previous, holidays), and whether it marks all-day and tentative events; how far ahead it reaches; its impact scale; how its times carry their zone; rate limits, documented and met; what its pages say about automated fetching and about commercial use, with the date read. Any row a source's pages don't answer shall say so. (covers `A0.5`)
- **AC-2** The guide shall name the source chosen by D-1's rule and, for each source tested hands-on, which of D-1's conditions it met. (covers `A0.5`)
- **AC-3** IF neither tested source meets D-1's rule, THEN the guide shall say which condition each failed and name no source as chosen.
- **AC-4** WHERE the chosen source needs an API key, both `assistant` `.env.example` files shall list it as `CALENDAR_API_KEY` with an empty value (`A0-skeleton` AC-29).

### Daily fetch and store

- **AC-5** WHILE the `assistant` service runs, WHEN its last successful calendar fetch is more than 24 h old, there is none, or the range it covered ends before now **[P]**, the service shall fetch the calendar from the chosen source, at most 1 h **[P]** after its previous attempt. (covers `A0.5`)
- **AC-6** WHEN a fetch succeeds, it shall replace only the stored events in the range it covered, with the source's events for that range: an event the source moved shows its new time, one the source dropped is gone, and events before that range stay as last fetched. (covers `A0.5`)
- **AC-7** The calendar fetch shall cover the source's current week and, once the source publishes it, its next week. **[P]** IF next week's request answers that it is not published (such as HTTP 404), returns no events or fails, THEN the fetch shall cover the current week only, count as successful, keep the stored events of next week's range, and log any next-week error other than not published. (covers `A0.5`)
- **AC-8** The calendar store shall hold, for each event, its time in UTC, its currency, its impact as one of `high`, `medium`, `low`, `holiday` or `unknown`, its title, and its forecast and previous values as the source gives them, or none. A source impact level with no plain match to the first four shall be stored as `unknown`. (covers `A0.5`)
- **AC-9** IF the source gives an event with no time (all day, or tentative), THEN the event shall be stored with no time and marked all-day or tentative, never given a time.
- **AC-10** The stored calendar shall survive a redeploy and a restart of the service, and be in the daily backup WHERE the target file sets `BACKUP_DIR` (`A0-skeleton` AC-33).
- **AC-11** IF a fetch of the current week fails (the source does not answer within 30 s **[P]**, refuses, rate-limits, or returns data that does not parse), THEN the stored events shall stay unchanged and the log shall name the source and the error; AC-5 tries again.
- **AC-12** IF the source returns no events for the current week, THEN the fetch shall count as failed by AC-11 and change no stored event.

### Commands

- **AC-13** WHEN the admin runs `asst calendar fetch`, the CLI shall fetch the calendar as the daily fetch does, print the range covered and the number of events stored, and exit 0. (covers `A0.5`)
- **AC-14** IF `asst calendar fetch` fails by AC-11 or AC-12, THEN it shall exit 1 with a message that names the source and what went wrong (unavailable, refused, rate-limited, unparseable or empty), and change no stored event.
- **AC-15** WHEN the admin runs `asst calendar list [--from YYYY-MM-DD] [--to YYYY-MM-DD] [--impact <level>]`, the CLI shall print one line per stored event in that range of days in the caller's time zone, oldest first, with time, currency, impact, title, forecast and previous, and exit 0. Without `--from` and `--to`, the range shall be today and the next 6 days **[P]**; without `--impact`, every level. (covers `A0.5`)
- **AC-16** The output of `asst calendar list` and `asst calendar fetch` shall show times in the caller's time zone with the UTC offset, as `./status.sh` does (`A0-skeleton` AC-23, ARCH-7.6); an all-day or tentative event shall show its date and the mark instead of a time.
- **AC-17** IF no event is stored in the range, THEN `asst calendar list` shall print a line saying so, with the time of the last successful fetch or that there is none, and exit 0.
- **AC-18** The `asst calendar` commands shall send requests only to the chosen source, never to our MT5 terminal, the bridge or `backtester`.

### Health

- **AC-19** The body of `GET /api/health` shall include the UTC time of the last successful calendar fetch, or `null` before the first. (covers `A0.5`)
- **AC-20** WHEN `./status.sh <target>` runs, it shall print the time of the last successful calendar fetch in the caller's time zone, and a line starting `WARNING calendar` WHEN it is more than 26 h **[P]** old or there is none.
- **AC-21** IF the last successful calendar fetch is stale or missing, THEN the service's health and the exit code of `./status.sh` shall stay as they would be without the calendar (`A0-skeleton` AC-24).

### Facts

- **AC-22** The guide shall list, one line each, the options not tried hands-on: the MQL5 calendar through our terminal (3.6) and the paid sources of 3.5, each with its price as read and why it was not chosen.
- **AC-23** The guide shall state, for at least one US release scheduled at 08:30 New York time, the UTC time `asst calendar list` shows for it, and whether that is 12:30 or 13:30 UTC as US daylight saving time requires on that date.
- **AC-24** The guide shall state which calendar, if any, FTMO's public news rule names, and whether its impact levels match the chosen source's (BIZ-2.4). FTMO stands in for the traders' prop firms: the founder has none, and FTMO is one of the most widely used (founder, 2026-12-25).

### Holidays and placeholder times

- **AC-25** WHEN a fetched event's impact is `holiday`, the calendar store shall hold it as all-day on the date the source gives it, with no time, whatever time the source gives (6.9). **[P]**
- **AC-26** WHERE the chosen source marks neither all-day nor tentative events (AC-1), the guide shall say that times the source gives may be placeholders, and the calendar store shall keep the time the source gives for each event whose impact is not `holiday`. **[P]**

## 6. Edge cases

- 6.1 Two events with the same time, currency and title (such as two speeches) → both stored.
- 6.2 A daylight saving change inside the fetched week → each time is converted with the offset the source gives for that event (AC-23 checks one).
- 6.3 The source has not published next week (Forex Factory's `ff_calendar_nextweek.json` answered 404 on Friday 2026-12-25, so it may never be published there) → only the current week is stored and the fetch succeeds (AC-7); the new week arrives with the first fetch after the stored range ends (AC-5).
- 6.4 The source is down for days → stored events stay (AC-11), `./status.sh` warns (AC-20); A3 decides what the brief says about a stale calendar.
- 6.5 `asst calendar fetch` run while the daily fetch runs → both store the source's events; the later one wins (AC-6).
- 6.6 Repeated `asst calendar fetch` runs hit the source's rate limit → exit 1 naming the rate limit (AC-14); the daily fetch is unaffected.
- 6.7 A currency code that is not 3 letters → the event is stored with its currency marked unknown (9.1).
- 6.8 `--from` after `--to`, or a malformed date → **[P]** `asst calendar list` exits 1 with a message that names the option.
- 6.9 A holiday given at a placeholder time that only orders the day's holidays (Forex Factory, 2026-12-24/25: EUR bank holidays at 02:01, 02:02 and 02:03 New York time, GBP at 03:00) → stored and shown as all-day on its date (AC-25, AC-16), never at that time.
- 6.10 A tentative event that the source gives with a placeholder time and no mark (likely in Forex Factory's feed) → stored with that time (AC-26); the guide warns that such times may be placeholders.
- 6.11 The source's week changes (Sunday 00:00 New York time for Forex Factory) → the stored range ends, so a fetch runs then, not up to 24 h later (AC-5); while the source still serves the old week, AC-5 tries again at most 1 h later.

## 7. Non-functional requirements

- 7.1 Load: no request to our MT5 terminal, the bridge or `backtester` (AC-18, `docs/README.md` 9.3); the source is fetched once a day, once more when the stored week ends (AC-5), plus retries, within its rate limits.
- 7.2 Cost: free sources only (D-1); no LLM calls.
- 7.3 Security: a source key, if any, lives only in `deploy/targets/<target>.env` (AC-4); no log line carries a request URL with a key, and no output of the ops scripts carries its value (`A0-skeleton` AC-28).
- 7.4 Observability: the last successful fetch in health and status (AC-19, AC-20); each fetch logs its range, event count or error.

## 8. Inputs (provenance)

- 8.1 Calendar events — [external: the source chosen by D-1, 1–2 requests per fetch **[P]** (current and next week), one fetch a day and one more when the stored week ends, plus at most one an hour while the source fails or still serves the ended week (AC-5); a few dozen manual fetches during the spike]
- 8.2 Price, terms, rate limits and fields of the sources in AC-1 and AC-22 — [external: their web pages, read once during the spike]
- 8.3 FTMO's news rule (AC-24) — [external: FTMO's public pages, read during the spike]
- 8.4 `asst` CLI, `./asst.sh`, `./status.sh`, health, target files, SQLite store and daily backup — [reused: `A0-skeleton` AC-23, AC-24, AC-29, AC-30, AC-33]
- 8.5 Display in the caller's time zone — [reused: `A0-skeleton` AC-23]

No LLM calls.

## 9. Untrusted inputs

- 9.1 Source fields (titles, currency codes, impact levels, forecast and previous texts) → control characters removed; a currency that is not 3 letters stored as unknown; an unknown impact stored as `unknown` (AC-8); kept as data, never run or followed, and quoted as data in later fact bundles (`assistant/main-spec` 4.8.2).
- 9.2 Web pages read for the guide → read by the implementer as data; only facts with their source and date go into the guide.

## 10. Decisions

- **D-1** **[P]** The spike tests two free sources hands-on, the Forex Factory weekly JSON feed first and financecalendar.com second, and builds the first that meets this rule: free; gives UTC-convertible times, currency, impact and title for at least the current week; stays within its rate limits at one fetch a day; and nothing on its pages forbids automated fetching for our own use. Terms on commercial use are recorded in the guide and revisited before A4.4. The source's own impact level is used as it is (founder, 2026-12-25). Why: free like the account source, no load on our terminal, and Forex Factory's impact scale is the one traders know. Rejected: the MQL5 calendar through our terminal — an EA in the single shared terminal and a `backtester` endpoint for data it must not hold (ARCH-5.5); paid sources — not free; scraping sites without a feed — fragile and against their terms.
- **D-2** Market dates (`assistant/main-spec` 3.4.2): holidays and bank holidays come from the calendar source and are stored by this block; quarter, half-year and year ends, and option and futures expirations, come from fixed rules that `A3-reminders` builds. The expirations that matter are the monthly CME options and the quarterly futures of EUR, GBP and gold (founder, 2026-12-25). Why: period ends are pure date rules, and CME expirations follow published contract rules no free calendar lists reliably. Rejected: expirations from the calendar source — not given by the sources tested.
- **D-3** **[P]** The calendar is one store shared by all traders, with no trader ID, in `assistant`'s SQLite (`assistant/main-spec` D-8). It refines main-spec 2.6, "every stored row is keyed by trader ID", to trader data only: the calendar is market data. Why: every trader sees the same events; per-trader copies would multiply fetches and rows for nothing. Rejected: rows per trader — no difference between them.
- **D-4** **[P]** `asst calendar fetch` and `asst calendar list` stay after the spike, read-only toward the source. Why: A3 and any later source change need the same check, as `bt mt5 depth` stayed (`B0-data-sources` D-4). Rejected: a throwaway script.
- **D-5** **[P]** The spike writes its comparison and choice to the guide (AC-1, AC-2); `implement` closes `assistant/main-spec` 7.4 with the chosen source. Why: as `B0-data-sources` D-3, no second spec round after the spike. Rejected: a spec change after the spike to record the source — one more round trip.

## 11. Open questions

_None._
