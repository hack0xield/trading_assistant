# Calendar source

Which free economic calendar `assistant` reads, and how the two sources considered compare. Result of the `A0-calendar` spike (D-1, D-5), run on 2026-12-25. Facts from web pages carry the date they were read; "not answered" means the source's pages that were read don't say, or the page did not answer.

## 1. Comparison

- **1.1** The Forex Factory column comes from two real requests to the feed, the Terms of Service and a forum thread on the feed's limits (both read on 2026-12-25 from copies saved in a browser, as `forexfactory.com` answers 403 to `curl`). The financecalendar.com column comes from its pages, its OpenAPI document and two requests without a key: a key needs an account and an approval of up to 7 days, so no live schedule was read.

| Row | Forex Factory weekly feed | financecalendar.com |
|---|---|---|
| Price, and what is free | Free, no account and no key: `https://nfs.faireconomy.media/ff_calendar_thisweek.json` answered 200 (2026-12-25). No price is stated on the pages read | Free Developer: US$0, no card, a key after approval of a request; release and central bank schedules only. Paid: US$4.99, US$9.99 and US$29 a month. Without a key, `/calendar` answered 401 and `/sample` (3 fixed events) 200 (2026-12-25) |
| Time | Given per event, date and time in one value | Free: `release_at_utc`, null when no exact instant is known (docs and sample, 2026-12-25) |
| Currency | Given, in the field `country` (`USD`, `EUR`) | Not given: the free answer has a country (`US`), which would have to be mapped; paid plans filter by currency (2026-12-25) |
| Impact | Given | Given on every plan (2026-12-25) |
| Title | Given (`title`) | Given (`name`) |
| Forecast, previous | Both given as text, empty when there is none; no actual value | Not in the free answer; paid plans only (2026-12-25) |
| Holidays | Given, as events with impact `Holiday` | Not in the free answer: paid plans add exchange holidays (2026-12-25) |
| Marks all-day and tentative events | No: an event has no such field. Holidays come with a time that only orders them (such as 02:01, 02:02, 02:03 New York time on 2026-12-25) | All-day: yes (`all_day`, and `time_precision`). Tentative: not answered for the free answer (2026-12-25) |
| How far ahead it reaches | The current week, from Sunday. `ff_calendar_nextweek.json` answered 404 (Friday 2026-12-25) | Free: from today (UTC) through 6 days later, at most 20 records an answer, so the past days of the current week are not included (2026-12-25) |
| Impact scale | `High`, `Medium`, `Low`, `Holiday` (all four in the week of 2026-12-20) | `high`, `medium`, `low` (2026-12-25) |
| How its times carry their zone | ISO 8601 with a UTC offset on each event, New York time (`2026-12-23T08:30:00-05:00`) | UTC, with `+00:00` or `Z` (2026-12-25) |
| Rate limits, documented | 2 downloads of a weekly file per 5 minutes and per IP address, a separate limit for each file format since March 2025; over it, an HTML "Request Denied" page comes instead of data; the file is updated at most once an hour (forum members' reports and the page's text as they quote it; read 2026-12-25) | Free: 10 successful answers a day and 100 a month, reset at 00:00 UTC; HTTP 429 over an allowance (2026-12-25) |
| Rate limits, met | None (one request to each of the two URLs) | None (two requests without a key) |
| Automated fetching | No page read forbids fetching the export. The Terms (last updated February 2023) say users may not access the services "using a method other than the interface and the instructions that FEI provides", and the export files are such an interface; the limit page asks to request them no more than once an hour (2026-12-25) | Offered for programs: REST API with a key; the terms say not to bypass rate limits or disrupt access for others (2026-12-25) |
| Commercial use | "The copying, republication or redistribution of FEED" (the calendar data), "in part or in whole, is explicitly prohibited", and FEI's content needs prior written consent to be copied or republished (Terms, read 2026-12-25) | Free Developer: personal use, internal tools and private development. Showing the data to customers needs Build or Scale, with attribution (2026-12-25) |

## 2. Choice

- **2.1** The source is the **Forex Factory weekly feed**. It is the first of the two in D-1's order and it meets D-1's rule.
- **2.2** D-1's conditions, per source tested:

| Condition | Forex Factory weekly feed (tested with the feed) | financecalendar.com (tested without a key only) |
|---|---|---|
| Free | Met | Met for the schedule, after approval |
| UTC-convertible times, currency, impact, title | Met | Currency not met: a country only. The rest per its docs and sample |
| At least the current week | Met | Not met: from today on only |
| Within its rate limits at one fetch a day | Met: a fetch makes 2 requests (this week and next week) | Met per its docs |
| Nothing forbids automated fetching for our own use | Met, with the warning in 2.3 | Met |

- **2.3** Warning on terms: the Forex Factory Terms forbid copying and republishing the calendar data (1, last row). Fetching the export for the founder's own use is taken as allowed. Storing it and showing it to other traders is republication unless Forex Factory consents in writing: revisit before `A4.4`.
- **2.4** Warning on times: the feed marks neither all-day nor tentative events, so a time it gives may be a placeholder (AC-26). `assistant` keeps the time the source gives, except for `Holiday` events, which it stores as all-day.
- **2.5** Asking for the feed again within 5 minutes can be refused (1, rate limits). One fetch a day is far below the limit.
- **2.6** Times check (target `local`, 2026-12-25): the US releases scheduled at 08:30 New York time on 2026-12-23, such as USD Core PCE Price Index m/m, show in `asst calendar list` as `2026-12-23 15:30:00 +02:00` (Kyiv), which is 13:30 UTC. That is right for that date: US daylight saving time is over, so New York is UTC-5; while it is in force (UTC-4) an 08:30 release is 12:30 UTC.

## 3. Not tried

- **3.1** MQL5 calendar through our MT5 terminal: free, part of the platform (docs, 2026-12-25); not chosen because it needs an EA in the single shared terminal and `backtester` to serve data it must not hold (D-1, ARCH-5.5).
- **3.2** Trading Economics: price not answered (its pricing pages state no figure; 2026-12-25); not chosen: paid API plans, not free.
- **3.3** Benzinga: price not answered (its pricing and calendar API pages answered 403 to `curl`, 2026-12-25); not chosen: paid, not free.
- **3.4** Financial Modeling Prep: price not answered (its pricing and calendar docs pages answered 403 to `curl`, 2026-12-25); not chosen: paid, not free.
- **3.5** Finnhub: the economic calendar needs premium access; its "Economic Data" plan is US$50 a month (docs and pricing page, 2026-12-25); not chosen: not free.
- **3.6** Apify scrapers: paid per use, such as US$0.002 per result plus US$0.005 per run start (`xtracto/forexfactory-calendar`, free tier) or US$0.0004 per event (`ichigowa/economic-calendar-pro`), on platform plans from US$0 with US$5 of usage a month to US$19 a month and up (2026-12-25); not chosen: not free, and they scrape Forex Factory's pages.

## 4. Prop firm news rule

- **4.1** FTMO stands in for the traders' prop firms (AC-24). Pages read with `curl` on 2026-12-25, all answered 200: the FAQ answer "Can I trade news?" (`https://ftmo.com/en/faq/can-i-trade-news/`, modified 2026-10-11 per its page data), the Economic Calendar (`https://ftmo.com/en/calendar/`) and Forbidden Trading Practices (`https://ftmo.com/en/forbidden-trading-practices/`, modified 2026-11-02). The FAQ index, Trading Objectives (`https://ftmo.com/en/trading-objectives/`) and Terms and Conditions (`https://ftmo.com/en/terms-and-conditions/`) pages hold no news rule in their text.
- **4.2** The rule: FTMO restricts order execution, Stop Loss, Take Profit and pending orders included, from 2 minutes before to 2 minutes after selected news releases, on symbols that include the affected currency or symbol only. Positions opened more than 2 minutes before the event may be held. It does not apply to Swing accounts or to accounts in the Challenge or Verification phase. Breaking it may end an FTMO Account or FTMO Instant Account (FAQ, 2026-12-25).
- **4.3** Calendar named: FTMO's own Economic Calendar, where the restricted events carry the note "Restricted event" (FAQ, 2026-12-25). No third-party calendar is named, Forex Factory included. Where FTMO's calendar gets its events: not answered (the page loads them by script, and its text names no provider; 2026-12-25).
- **4.4** Impact levels restricted: none. The rule lists named events per currency, not an impact level (FAQ, 2026-12-25):

| Currency | Restricted events | Instruments affected |
|---|---|---|
| USD | Federal Funds Rate & Statement; Non-Farm Employment Change; Unemployment Rate & Wages; Advance GDP q/q; FOMC Meeting Minutes; CPI y/y | Forex pairs with USD, gold (XAUUSD), US indices (US2000.cash, US500.cash, US100.cash, US30.cash), DXY |
| EUR | Main Refinancing Rate | Forex pairs with EUR |
| GBP | Official Bank Rate & MPC Votes; CPI y/y | Forex pairs with GBP |
| CAD | Overnight Rate/BOC Rate Statement; CPI m/m; Employment Change/Unemployment Rate | Forex pairs with CAD |
| AUD | Cash Rate & RBA Statement; Employment Change/Unemployment Rate; CPI m/m; CPI y/y; GDP q/q | Forex pairs with AUD |
| NZD | Official Cash Rate & RBNZ Rate Statement; Employment Change/Unemployment Rate; CPI q/q; GDP q/q | Forex pairs with NZD |
| CHF | SNB Policy Rate | Forex pairs with CHF |
| — | Crude Oil Inventories | Crude oil (USOIL.cash, UKOIL.cash) |

- **4.5** FTMO's calendar filters by low, medium and high impact (its page description, 2026-12-25). Whether it has a holiday level: not answered.
- **4.6** Match with the Forex Factory feed: by name, FTMO's three levels are the feed's `Low`, `Medium` and `High`; the feed adds `Holiday`. The rule itself does not follow impact, so the feed's `High` events are not FTMO's restricted list: in the week of 2026-12-20 the feed marked `High` three events the list does not name (CAD GDP m/m, USD Core PCE Price Index m/m, JPY BOJ Gov Ueda Speaks), and no listed event fell in that week. Whether every listed event is `High` in the feed: not answered from the one week read.
- **4.7** Forbidden Trading Practices also forbid gap trading by opening trades when major global news, macroeconomic events, or corporate reports or earnings are scheduled and might affect the market, with no time window or impact level given (2026-11-02 version, read 2026-12-25).

## 5. Market date rules

- **5.1** The fixed rules for expirations and US holidays (`A3-reminders` tables 5.1 and 5.2, D-3), checked on 2026-12-29. `cmegroup.com` closed or timed out every direct request (`curl` and a page fetch), so its pages were seen only as extracts in search results; CME's rule filings at `cftc.gov` were read in full text.

| Rule | Result | Source |
|---|---|---|
| EUR and GBP futures: 2 business days before the third Wednesday | Agrees | EUR: CME's contract specs of the Euro FX and E-mini Euro FX futures (extracts). GBP: `discounttrading.com/currency-futures.html` (extract, not CME) |
| EUR and GBP monthly options: the second Friday before the third Wednesday, the business day before it on an Exchange holiday | Agrees, except Good Friday | GBP: CME rule 251A01 in the filings `cftc.gov/filings/ptc/ptc061517cmedcm002.pdf` and `ptc111822cmedcm002.pdf` (read). EUR: CME's EUR/USD monthly options calendar, April 2027 contract, last trade 2027-04-09 (extract) |
| The same options on a Good Friday | Differs: CME kept Friday 2026-04-03 as a valid expiry date for EUR/USD and GBP/USD monthly options | CME Special Executive Report 9528 of 2025-03-12 and CME Clearing's Good Friday 2026 advisory (extracts) |
| Gold options: 4th last business day of the month before the contract month, a business day earlier on a Friday or the day before a holiday | Agrees | COMEX rule 115101.E in `cftc.gov/filings/ptc/ptc090916comexdcm001.pdf` (read); CME's gold option contract specs (extract) |
| Gold futures: 3rd last business day of the contract month; February, April, June, August, October, December | Agrees | COMEX rule 113102.E; months in CME Special Executive Report 9637R (extracts) |
| A fixed-date holiday on a Saturday is held on the Friday before | Differs for New Year's Day: none is observed for Saturday 2028-01-01, and Friday 2027-12-31 is a trade date. Agrees for Juneteenth and Christmas 2027 | CME's holiday calendar (extract). The December 2021 gold future, also before a Saturday New Year's Day, expired on 2021-12-29 (Barchart, TradingView; extracts), which counts 2021-12-31 as a business day |
