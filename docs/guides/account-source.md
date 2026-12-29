# Account source

How the admin connects MT5 accounts that `assistant` reads through Myfxbook with the investor password, and how Myfxbook compares with MetaApi, the paid alternative. Result of the `A0-account-source` spike (D-4), started on 2026-12-25 on the `local` target. Myfxbook is the one source built and read, and only read (D-1, D-3, D-5); MetaApi is compared from its pages only. Facts from web pages carry the date they were read.

## 1. Comparison

- **1.1** "Given" means `asst account probe` printed a value for the test accounts on `local` on 2026-12-25. "In the docs" means the source's API pages list the field, but no real value has come through yet. The MetaApi column comes from its docs, pricing page, terms and checkout only: it needs payment, so nothing was read from it and its field and refresh delay rows read `not measured: needs payment` (D-1).

| Row | Myfxbook | MetaApi |
|---|---|---|
| Works with the investor password alone | Yes: both test accounts connected with it (2026-12-25) | not measured: needs payment. Its site took MetaQuotes-Demo's investor password when the account was added (2026-12-25) |
| Account list: ID, MT5 login, MT5 server, account name | ID and login given. The server is the broker's name (`MetaQuotes`, `Admiral Markets`), not the MT5 server name. The name is the account's name on Myfxbook | not measured: needs payment |
| Currency | Given | not measured: needs payment |
| Leverage | Not given: the answer has no such field | not measured: needs payment |
| Balance | Given | not measured: needs payment |
| Equity | Given | not measured: needs payment |
| Time the source last updated the account | Given without a zone, in UTC (4.2); shown converted | not measured: needs payment. Its docs list no update time in account information (2026-12-25) |
| Position: symbol, side, volume, open time, open price | Given with the investor password (4.3, 2026-12-28), in the format of closed trades: no broker suffix, broker time to the minute | not measured: needs payment |
| Position: stop loss, take profit | Given; 0 means unset, also after one was removed (4.3, 2026-12-29) | not measured: needs payment |
| Position: swap, floating profit | Given; the profit does not include the swap (4.3) | not measured: needs payment |
| Closed trade: symbol, side, volume | Given; the symbol loses the broker's suffix (`BTCUSD-T` shows as `BTCUSD`) | not measured: needs payment |
| Closed trade: open and close time | Given, without a zone, to the minute | not measured: needs payment |
| Closed trade: open and close price | Given | not measured: needs payment |
| Closed trade: stop loss, take profit | Only the level that closed the trade: the stop loss on a stop-loss hit, the take profit on a take-profit hit. The other one, and both after a close by market order, are 0 though the trade had them, so 0 does not mean unset (4.3) | not measured: needs payment |
| Closed trade: profit, commission, swap | Given; the swap is Myfxbook's `interest`. `profit` already includes the swap and the commission (4.3) | not measured: needs payment |
| Deposit or withdrawal: kind, time, amount | Deposit given; no withdrawal on the test accounts | not measured: needs payment |
| A trade split into deals (partial closes) | One row per closed trade, open and close together; no partial close seen | not measured: needs payment. Its docs give deals, not trades: a closing deal names its position (2026-12-25) |
| Refresh delay measured | 3 h 35 min to 4 h 23 min from close to the first probe showing the trade, on 4 trades (4.2; `local`, 2026-12-25). Myfxbook updated the account at 12:40 and next at 17:06 UTC, on Auto Update; on 2026-12-28 two updates were 5 h 15 min apart (4.3) | not measured: needs payment |
| Oldest closed trade returned | MetaQuotes-Demo: the trade opened 2026-12-07, all its history (13 entries, under the limit of 50). Admirals Trade.MT5: all 4 trades and the deposit. At most the last 50 transactions (docs, 2026-12-25) | not measured: needs payment. Not stated on the pages read (2026-12-25) |
| Time zone of its times (`assistant/config/account-time-zones.json`) | Depends on the broker server, so the file holds `null` (D-4): trade and transfer times are the broker's server time, to the minute (Admirals: UTC+2, 2026-12-25), as the API page says; the update time is UTC | UTC: every time carries it (docs, 2026-12-25), so the file has no MetaApi key |
| Rate limits, documented (2026-12-25) | None for the methods used. Only `get-community-outlook` is limited (free: 100 requests per 24 h) | CPU credits. Per application, times the number of deployed accounts: 1,000 per s, 6,000 per min, 18,000 per h, 43,200 per 6 h. Per account: 5,000 per 10 s. Account information or positions cost 50; deals by time range cost 75 + 0.65 per deal. HTTP 429 when exceeded |
| Rate limits met | None in the spike so far | not measured: needs payment |
| Free tier: what works without a payment method | Everything the spike uses: the Auto Update plan (delayed) is free; live tracking ("Live (Verified)") costs USD 5 per month per account, charged yearly (2026-12-25) | One account at a time: added and deployed on its site without a payment method (2026-12-25), found undeployed later that day. The pricing page offers a subscription from USD 30 per month with a 7-day trial, one free MT account, a USD 5 signup bonus, and API access billed by use on top (2026-12-25). The terms limit free tier use to personal use or testing your own applications (1.3) |
| Price per account, one-time | None (2026-12-25) | USD 2.10 (checkout, 2026-12-25). The first deployment was USD 0; it may differ after deploying and undeploying several accounts in turn |
| Price per account, running | None on Auto Update; USD 5 per month for live tracking (2026-12-25) | USD 0.0126 per hour while deployed (`cloud-g2`; checkout, 2026-12-25) |
| How it holds the investor password: encrypted | Not stated on the pages read (2026-12-25) | Not stated on the pages read (2026-12-25) |
| Deletable through its API | No: the API has no method that adds, changes or removes an account (2026-12-25) | Yes: the account management API can update and delete an account (2026-12-25) |
| Where it is hosted | Not stated on the pages read (2026-12-25) | The account runs in the region chosen for it (London when the account was added on 2026-12-25). The privacy policy (effective 2024-04-30) says information is stored on servers in the UK and US (read 2026-12-25) |
| Other people's accounts in one login | See 1.2 | See 1.3 |

- **1.2** Myfxbook, API page (v1.38, read 2026-12-25): "The API allows access to personal information only", and software built on it should be free. Its terms of use (`https://www.myfxbook.com/terms`) answer 403 to automated fetches, so the terms page was not readable automatically.
- **1.3** MetaApi, terms of use (effective 2025-04-24, `https://metaapi.cloud/terms_hlc_us`, read 2026-12-25): services may not be resold and are for your own use or for end users you serve, without competing with MetaApi (clauses 7 and 8). The free tier is for personal use or testing your own applications, not commercial use, and its token may not be entered into a third-party service (clause 5). A provider of commercial software may not steer its users to the free tier (clause 6). The API also has a configuration link with which an end user enters the login and password, which MetaApi then does not disclose.

## 2. Connect an account

Only the investor password is used; never give a source the master password. Our code never sees either (D-3). Site labels may differ from the ones below.

- **2.1** Myfxbook: sign in at `https://www.myfxbook.com`, add an account to your portfolio, choose MetaTrader 5 with Auto Update, and enter the account number, the investor password and the broker server. Wait until the account shows data. Leave live tracking off to stay free.
- **2.2** Myfxbook credentials for the target file: `MYFXBOOK_EMAIL` and `MYFXBOOK_PASSWORD`, the login of that Myfxbook account. A session is bound to the login IP and lasts 1 month (read 2026-12-25); each `asst account` command logs in again, so nothing has to be renewed. No login limit is documented.
- **2.3** Put the two variables in `assistant/deploy/targets/<target>.env`, the password in single quotes (`MYFXBOOK_PASSWORD='ab$cd#ef'`): compose reads a `$` in an unquoted value as a variable, so `ab$cd#ef` would reach Myfxbook as `ab#ef`. Then run `./deploy.sh <target>` from `assistant/`; a target other than `local` needs a clean git tree. While either is empty or missing, the `asst account` commands that read Myfxbook (`list`, `probe`, `add`) fail, naming it, and nothing is polled (6.4); the chat runs as before.
- **2.4** Find the account ID: `./asst.sh <target> account list`. Then `./asst.sh <target> account probe <id>`, with `--from YYYY-MM-DD --to YYYY-MM-DD` for another range than the last 30 days.

## 3. Paid alternative

- **3.1** MetaApi is not built: it needs payment, and without paying we can't check that our code works with it (D-1). `assistant/main-spec` 8.5.5 keeps it as a later feature; adding it as a second source is A2-accounts' decision.
- **3.2** What it would cost (2026-12-25): USD 2.10 once per account plus USD 0.0126 per hour while the account is deployed (checkout), so USD 9.07 per account for 30 days deployed (720 h); and a subscription from USD 30 per month, with API access billed by use on top (pricing page). Its free tier holds one account, which was undeployed the day it was added, and its terms limit it to personal use or testing (1.3).
- **3.3** What it would give, by its docs (2026-12-25): times in UTC, deals rather than trades, an API that can delete an account, and the rate limits of section 1. Whether it reads every field from the investor password alone was not measured (section 1).

## 4. Results per test account

Read on `local` on 2026-12-25 with `asst account probe`, Myfxbook on the Auto Update plan.

- **4.1** MetaQuotes-Demo on Myfxbook:
  - Came through: currency, balance, equity, update time; 12 closed trades with every field; the opening deposit with kind, time and amount. The balance equals the deposit plus the trades' profit.
  - Did not come: leverage (no such field in the answer). The account list shows the broker name `MetaQuotes` instead of the server `MetaQuotes-Demo`.
  - Not seen yet: open positions (the source returned an empty list) and withdrawals.
- **4.2** The second account, an Admirals demo (`AdmiralsSC-Demo`, Zero.MT5, EUR), on Myfxbook:
  - Came through: currency, balance, equity, update time; the opening deposit with kind, time and amount.
  - Did not come: leverage. The account list shows `Admiral Markets` instead of the server `AdmiralsSC-Demo`.
  - Not seen yet: open positions (empty list) and closed trades (none yet).
  - The refresh delay was measured on a third account, an Admirals Trade.MT5 demo (EUR): on 25 Dec no forex session was open and Zero.MT5 has no crypto. Four 0.01-lot trades on `BTCUSD-T` and `ETHUSD-T`, opened and closed by a script through the founder's local MT5 terminal, closed at 12:45:45, 12:56:52, 13:28:57 and 13:33:52 UTC. Probes every 2 to 5 minutes showed only the deposit, `updated 12:40`, until the run at 17:08:40 UTC, which showed all 4 with every field and `updated 17:06`. So the delays were 4 h 23 min, 4 h 12 min, 3 h 40 min and 3 h 35 min; Myfxbook updated about 4.5 h apart.
  - Times: Myfxbook gave the deposit at 14:34 and the trades' closes at 14:45, 14:56, 15:28 and 15:33: the broker's server time (UTC+2), seconds cut. The update times 12:40 and 17:06 are UTC.
- **4.3** Open positions, checked on `local` on 2026-12-28 and 29 on the Admirals Trade.MT5 demo of 4.2 (hedging): four positions held over several updates, then closed by a script with market orders. Nothing of AC-21's list was shown unreadable, so the paid alternative (section 3) is not called for (D-1).
  - Myfxbook reads open positions from the investor password. Each came as its own row, also two equal ones (same symbol, side, volume, minute and price), in the same order in both reads.
  - A position and its closed trade gave the same symbol (`BTCUSD-T` as `BTCUSD` in both), side, volume (`"0.10"`), open time (broker time, to the minute) and open price.
  - Open positions give the stop loss and take profit as set, 0 when unset or removed.
  - Closed trades gave `sl` 0 and `tp` 0, also the one with a stop loss at 1.04675 and the one with a take profit at 1.04664 until the close. These were closed by a script's market orders, which give both as 0 (see the AC-14 item below). Not tried: a close by hand in the terminal.
  - A closed trade's `profit` includes the swap: 0.44 profit and -0.26 swap in the terminal came as `profit` 0.18, `interest` -0.26; the four `profit` values add up to the balance change, -8.10 EUR. An open position's `profit` does not include it. Commission was 0.
  - Updates came at 15:16, then 20:31 UTC on 2026-12-28, 5 h 15 min apart, and at 05:31 and 09:06 UTC on 2026-12-29.
  - Stop loss hit, take profit hit (A2-closed-trade-values AC-14): on 2026-12-29 the server closed two `EURUSD-T` trades, each with both levels set, one at its stop loss 1.06695 and one at its take profit 1.06704. Myfxbook gave the first `sl` 1.06695, `tp` 0, `profit` -0.2 and the second `tp` 1.06704, `sl` 0, `profit` 0.04: only the level that closed the trade. A trade with both, closed by a script's market order, gave `sl` 0 and `tp` 0. No value was other than 0 or the trade's own.
  - Commission (A2-closed-trade-values AC-14): Myfxbook's `profit` includes the commission. An `EURUSD-Z` 0.01-lot trade on the Zero.MT5 demo of 4.2, opened and closed at 1.06732 on 2026-12-29, had in the terminal profit 0.00, swap 0 and a commission of -0.03 on each of its two deals. Myfxbook gave `profit` -0.06, `commission` -0.06, `interest` 0: `commission` repeats what `profit` already holds.
- **4.4** What Myfxbook shows for a wrong investor password or an unknown broker server was not tried.

## 5. Options not tried

Prices read on 2026-12-25 (D-1).

- **5.1** A second MT5 terminal of our own, logging in to each account in turn: not chosen, since it needs a second host and Wine setup and its data gets staler as accounts grow; the fallback if neither Myfxbook nor MetaApi will do.
- **5.2** FiveSocket: USD 9.99 per month for 1 account, 29.99 for 5, 79.99 for 20; 7 days or 100 calls free. Not chosen: not free.
- **5.3** mtapi.io: its address now redirects to `mrpc.pro`, MetaRPC's site (5.4). Not chosen: not free.
- **5.4** MetaRpc (`mrpc.pro`): USD 4 per terminal per month (720 h), lower at volume, minimum top-up USD 1. Not chosen: not free.
- **5.5** Unofficial MT5 protocol libraries: not chosen, reverse-engineered and fragile, possibly against MetaQuotes' terms.
- **5.6** MQL5 Signals: not chosen, no API, only scraping.

## 6. Accounts in the chat

The assistant reads connected accounts from its own store, which the service fills by polling Myfxbook (`A2-accounts`). The commands run from `assistant/`.

- **6.1** Only the admin adds accounts: on Myfxbook's site, under our one Myfxbook login (2.1, 2.2), then linked to a trader here. Why: Myfxbook's API can't add accounts and is for personal information only (1.2). Traders connecting their own accounts waits until a second trader joins (A4.4) (`A2-accounts` D-1).
- **6.2** Link an account to a trader: add it on Myfxbook (2.1) and wait until it shows data; find its ID with `./asst.sh <target> account list`, which also shows the trader each account is linked to, or `not connected`; then `./asst.sh <target> account add <trader> <id> --zone <zone>`, where `<trader>` is the ID given to `asst trader add`, or without `--zone` while the zone isn't known. This is `asst account add`: it reads the account once, stores it, and prints its balance, equity, update time and the number of history entries stored. An account is linked to at most one trader.
- **6.3** Set or clear its broker zone: `./asst.sh <target> account set-zone <id> <zone>`, or `none` instead of the zone (`asst account set-zone`). Stored times are converted when read, so a zone set later applies to past trades too.
- **6.4** The service polls every connected account every 15 min, while Myfxbook itself updates an account hours apart (4.2). `./status.sh <target>` shows the last successful poll, and a `WARNING accounts` line with the reason when the last one failed or did not run.
- **6.5** Remove it: `./asst.sh <target> account remove <id>` (`asst account remove`) unlinks the account and deletes everything stored of it. The account stays on Myfxbook; delete it on its site. Added again, only Myfxbook's last 50 history entries come back.
- **6.6** Pick the zone: it is the time zone of the broker server's clock, as an IANA name. Compare the time in the MT5 terminal's Market Watch (or a fresh trade's time there, or in `account probe`) with UTC, then take a zone with that offset that changes clocks as the broker does: `Europe/Athens` for a server on UTC+2 in winter and UTC+3 in summer, `Etc/UTC` for one on UTC. The Admirals demo read UTC+2 on 2026-12-25 (4.2). Without a zone the assistant gives the trade times as broker time, marked as not converted.
- **6.7** DST caveat: a broker that changes its clock on US dates doesn't match an EU zone such as `Europe/Athens` for about 3 weeks a year, and converted times are then an hour off (`A2-accounts` 6.4).
