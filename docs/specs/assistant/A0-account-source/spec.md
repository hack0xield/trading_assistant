# A0: account source spike: read traders' MT5 accounts through Myfxbook

- Status: done
- Stage: `A0.4`
- Sources: founder's interview (2026-12-25); `roadmap-assistant.md` A0.4; BIZ-1.4, BIZ-1.5, BIZ-2.3, BIZ-8.2, BIZ-10.4; ARCH-3.1, ARCH-3.7, ARCH-3.8, ARCH-4.3, ARCH-7.2, ARCH-7.6; `assistant/main-spec` block 2, 2.4, 3.2.2, 3.2.3, 4.3.3, 4.7, 8.5.5, D-9, 7.3; `B0-data-sources` D-3, D-4 (spike pattern); `A0-skeleton` AC-23, AC-30 (`asst.sh`, time display); Myfxbook API pages, MetaApi docs, pricing page, terms and checkout (read 2026-12-25)
- Supersedes: —
- Changed later: `A2-accounts` (2026-12-28, after this spec was done): AC-2, AC-5

## 1. Problem and motivation

- 1.1 Discipline coaching, the challenge guard, news warnings and account questions in chat (BIZ-5.1–5.4, BIZ-4.3, BIZ-8.2) need each trader's balance, equity, open positions and closed trades. Our server's single MT5 terminal can't log in to traders' accounts without dropping the demo account the live runs trade on (ARCH-3.1–3.4), so a separate read-only source is needed, reached with the investor password (BIZ-1.4, ARCH-3.7).
- 1.2 Before A2 builds on it, the founder needs to know whether Myfxbook reads the data A2 uses, how fresh it is, what it costs and how it holds credentials, and what the paid alternative, MetaApi, would cost. The source must be free: a fee per account is not an option for now (founder, 2026-12-25), and MetaApi needs payment (D-1).
- 1.3 The user is the admin (the founder), who connects the test accounts and reads the results. Traders connecting their own accounts comes in A2-accounts (`assistant/main-spec` block 7).

## 2. Goals

- 2.1 Read an MT5 account through its investor password from `assistant`, through Myfxbook (D-1).
- 2.2 `asst account list` and `asst account probe` *(new commands)* that show what Myfxbook holds, kept for A2-accounts and for any later source change (D-5).
- 2.3 One admin guide, `docs/guides/account-source.md`, that compares Myfxbook with MetaApi, the paid alternative, and gives the steps to connect an account; measured facts in `assistant/INSIGHTS.md`, and Myfxbook's time-zone rule in `assistant/config/account-time-zones.json` (D-4).
- 2.4 MetaApi's prices, per account and by subscription, so the founder knows what the paid alternative costs.

## 3. Non-goals

- 3.1 `A2.1`: connecting accounts from the chat app, storing accounts or account state in SQLite, polling, and the `get_account_state` and `get_trades` tools. These belong to A2-accounts (block 7), which also settles how a trader hands over credentials (`assistant/main-spec` D-9).
- 3.2 `A2.2`, `A2.3`: discipline flags and the challenge guard. The spike only records the freshness they will have to work with.
- 3.3 A second MT5 terminal of our own, logging in to each account in turn. It needs a second host, since only one terminal runs per server (ARCH-3.1), and the founder chose a free cloud source first (D-1). The guide gives it one line as the fallback.
- 3.4 Paid sources other than MetaApi (such as FiveSocket, mtapi.io, MetaRpc): one line each in the guide; no hands-on test.
- 3.5 Buying anything. Myfxbook is used on its free tier only (D-1).
- 3.6 A source setting or a second source in code (no `ACCOUNT_SOURCE`, no `--source`): Myfxbook is the only source; adding a second one later is A2-accounts' decision (D-1, D-2).
- 3.7 Placing, changing or closing an order on any account through a source (BIZ-1.5, ARCH-7.2).
- 3.8 Creating, deploying, undeploying or deleting accounts in a source from our code. The founder does it on the source's site, so our code never starts a paid resource (D-3, D-5).
- 3.9 MetaApi in code and in hands-on tests — it needs payment, and without paying we can't check that our code works with it (D-1). The guide keeps it as the paid alternative from its docs and checkout (AC-17); `assistant/main-spec` 8.5.5 keeps it as a later feature.

## 4. User stories

- 4.1 As the admin, I add a test account on Myfxbook's site with its investor password, run `./asst.sh server account list`, then `./asst.sh server account probe <id>`, so that I see its balance, positions and trades as the assistant will see them.
- 4.2 *Dropped 2026-12-25 by D-1: MetaApi is not built, so there is no switch to it.*

## 5. Acceptance criteria

### Source setting

- **AC-1** The `assistant` target files shall take the Myfxbook login as `MYFXBOOK_EMAIL` and `MYFXBOOK_PASSWORD`, and both `.env.example` files shall list these two with empty values and no other account source variable. (covers `A0.4`)
- **AC-2** IF `MYFXBOOK_EMAIL` or `MYFXBOOK_PASSWORD` is empty or absent, THEN only the `asst account` commands shall fail, each with exit 1, a message that names the missing variable and no request sent, while the `assistant` service deploys, starts and serves the chat as before. *Changed after this spec was done, by `A2-accounts` AC-8, AC-26, 2026-12-28: `asst account set-zone` and `asst account remove` still work without them, and the account poller stays idle, with health saying why.*
- AC-3 *Dropped 2026-12-25 by D-2: no source setting.*
- AC-4 *Moved to AC-2.*

### `asst account list`

- **AC-5** WHEN the admin runs `asst account list`, the CLI shall print one line per MT5 account Myfxbook holds for our login, with Myfxbook's account ID, the MT5 login, the server as Myfxbook gives it (the broker's name, such as `MetaQuotes` or `Admiral Markets`, not the MT5 server name; guide `docs/guides/account-source.md` section 1) and the account name, and exit 0. (covers `A0.4`) *Changed after this spec was done, by `A2-accounts` AC-7, 2026-12-28: each line also shows the trader the account is linked to, or that it is not connected.*
- **AC-6** IF Myfxbook holds no account for our login, THEN `asst account list` shall print a line saying so, naming Myfxbook, and exit 0.

### `asst account probe`

- **AC-7** WHEN the admin runs `asst account probe <account_id>`, the CLI shall print, from Myfxbook, the account's currency, leverage, balance and equity, and the time Myfxbook last updated the account, and exit 0. (covers `A0.4`)
- **AC-8** WHEN `asst account probe` runs, it shall then print one line per open position, ordered by open time, with symbol, side, volume, open time, open price, stop loss, take profit, swap and floating profit. (covers `A0.4`)
- **AC-9** WHEN `asst account probe` runs with `--from YYYY-MM-DD --to YYYY-MM-DD`, it shall then print one line per closed trade and per deposit or withdrawal whose close time falls on those days, oldest first. The days are UTC days while `assistant/config/account-time-zones.json` holds a zone for `myfxbook`, and the days of the times as Myfxbook gives them (the broker's server time) while it holds `null` (AC-12, D-4); the heading of these lines shall name the range and say it is in UTC, or, under `null`, that it is not converted. A trade line shall carry symbol, side, volume, open and close time, open and close price, profit, commission and swap; a deposit or withdrawal line shall carry its kind, time and amount. Without the options, the range shall be the 30 days ending on today's UTC date **[P]**. (covers `A0.4`)
- AC-10 *Dropped 2026-12-25 by D-2: no `--source`.*
- **AC-11** IF Myfxbook does not give a field of AC-7–AC-9, THEN `asst account probe` shall show that field as not provided, never as 0 or as an estimate (`assistant/main-spec` 2.4).
- **AC-12** The output of `asst account probe` and `asst account list` shall show times in the caller's time zone with the UTC offset, as `./status.sh` does (`A0-skeleton` AC-23, ARCH-7.6), and money in the account currency with 2 decimals. Myfxbook's account update time (AC-7) is UTC (measured, guide `docs/guides/account-source.md` 4.2), so it shall always be shown converted. Myfxbook's trade and transfer times are the broker's server time without a zone: the probe shall convert them by the zone `assistant/config/account-time-zones.json` holds for `myfxbook` (D-4), and where that value is `null`, show each as Myfxbook gave it, marked as not converted.
- **AC-13** IF Myfxbook refuses our credentials, THEN `asst account` shall exit 1 with a message that names Myfxbook and says the credentials were refused.
- **AC-14** IF the account ID is not among the accounts Myfxbook holds for our login, THEN `asst account probe` shall exit 1 with a message that names the account ID and says Myfxbook does not hold it.
- **AC-15** IF Myfxbook does not answer within 30 s **[P]**, THEN `asst account` shall exit 1 with a message that names Myfxbook as unavailable.
- **AC-16** The `asst account` commands shall send only read requests to Myfxbook: no order, no change to any account and no account creation or deletion (D-3, D-5). (covers `A0.4`)
- **AC-23** IF Myfxbook returns 50 history entries for the account, its documented cap (at most the last 50 transactions; guide `docs/guides/account-source.md` section 1), THEN `asst account probe` shall print one line saying that older entries in the range may be missing.

### Guide and facts

- **AC-17** The guide `docs/guides/account-source.md` shall have a comparison table with one column each for Myfxbook and MetaApi and one row each for: works with the investor password alone; each field of AC-7–AC-9 given or not; refresh delay measured (AC-19); oldest closed trade returned; time zone of its times (for Myfxbook, the IANA zone name `assistant/config/account-time-zones.json` holds, or that it depends on the broker server, D-4; for MetaApi, as its docs give it); rate limits, documented and met; free tier limits (what works without a payment method); price per account, one-time and running, and any subscription it requires, with the date it was read; how it holds the investor password (encrypted or not, deletable through its API, where it is hosted); and what its terms say about adding other people's accounts to one login. The MetaApi column shall be filled from its docs, pricing page, terms and checkout; its field rows and its refresh delay row shall read `not measured: needs payment`, and any other row its pages don't answer shall say so (D-1). (covers `A0.4`)
- **AC-18** The guide shall give the steps to connect an MT5 account on Myfxbook with its investor password, to put the Myfxbook login in a target file (AC-1), and to find the account's ID with `asst account list`. (covers `A0.4`)
- **AC-19** The file `assistant/INSIGHTS.md` shall hold Myfxbook's refresh delay, with its date and the target it was measured on: for at least 3 trades **[P]** closed by hand on the second test account (6.1), the time from the close, as the UTC time the founder notes when closing it, to the first `asst account probe` run on that target that shows it. The close time MT5's history window shows (server time) is the second check (D-4). (covers `A0.4`)
- **AC-20** The guide shall state, for each of the two test accounts (8.5), whether `asst account probe` read every field of AC-7–AC-9 from Myfxbook with the investor password alone, and for each field it could not read, what Myfxbook returned instead. (covers `A0.4`)
- **AC-21** IF Myfxbook cannot read balance, equity, open positions or closed trades of a test account from its investor password, THEN the guide shall say so and name MetaApi as the paid alternative (D-1).
- **AC-22** The guide shall list, one line each, the options not tried hands-on: the self-hosted second terminal (3.3), FiveSocket, mtapi.io and MetaRpc with their price as read, the unofficial MT5 protocol libraries and MQL5 Signals, each with why it was not chosen (D-1).

## 6. Edge cases

- 6.1 Measuring the refresh delay on MetaQuotes-Demo would need a trade opened by hand on the account the live runs trade on, which on a netting account merges with their positions (ARCH-3.8) → on MetaQuotes-Demo the spike only reads what the live runs left; trades for AC-19 are opened and closed by hand on the second test account only.
- 6.2 Weekend or market closed → the probe still reads the last state; Myfxbook's update time (AC-7) shows how old it is.
- 6.3 Myfxbook refreshes on its own schedule, possibly minutes apart → accepted (founder, 2026-12-25); AC-19 measures it and AC-7 shows the update time on every probe.
- 6.4 Wrong investor password, or a broker server Myfxbook does not know → the probe prints what Myfxbook gives, or exits 1 by AC-14 when Myfxbook does not hold the account; the guide records what Myfxbook shows for it.
- 6.5 *Dropped 2026-12-25 by D-1: MetaApi is not used.*
- 6.6 A closed trade split into several deals (partial closes) → printed as Myfxbook reports it; the guide notes whether Myfxbook joins deals into trades.
- 6.7 A trade comment or account name with control characters → cleaned before printing (9.1).
- 6.8 The Myfxbook session expires between commands → the command logs in again; the guide records the login limits found.
- 6.9 `assistant/config/account-time-zones.json` missing, or its `myfxbook` value neither `null` nor a known IANA zone name → **[P]** `asst account probe` exits 1 with a message that names the file and what is wrong with it.

## 7. Non-functional requirements

- 7.1 Security: the investor passwords never pass through our code; they are entered on Myfxbook's site (D-3). Our Myfxbook login lives only in `deploy/targets/<target>.env` (ARCH-2.4). No command or log prints a credential, a session ID or a request URL that carries one.
- 7.2 Load: the spike never touches our MT5 terminal or the bridge (overlay 9.3). Each `asst account` command sends a handful of requests and keeps within Myfxbook's documented rate limits.
- 7.3 Cost: Myfxbook's free tier only; MetaApi is not used (D-1); nothing in our code can start a billed resource (AC-16).

## 8. Inputs (provenance)

- 8.1 `asst` CLI, `./asst.sh <target>`, target files and the caller's-zone time display — [reused: `A0-skeleton` AC-23, AC-30, AC-32]
- 8.2 Myfxbook API — [external: Myfxbook, per command 1 login plus at most 3 reads **[P]**; a few dozen commands during the spike, mostly for AC-19]
- 8.3 MetaApi, for the guide's MetaApi column only; its API is not called (D-1) — [external: its docs, pricing page, terms and checkout, read once during the spike]
- 8.4 Price, terms, credential handling and rate limits of Myfxbook and of the options in AC-22 — [external: their web pages, read once during the spike]
- 8.5 Test accounts — [external: MetaQuotes-Demo through its investor password, and a second test account on another MT5 server: ask the founder for it when the spike starts; both connected by the founder on Myfxbook's site (D-3)]
- 8.6 Time-zone rule for Myfxbook — [deterministic: `assistant/config/account-time-zones.json`, filled in by the spike (D-4)]
- 8.7 Close times of the AC-19 trades — [external: noted by the founder in UTC during the trade window, and read from MT5's history window in server time]

No LLM calls.

## 9. Untrusted inputs

- 9.1 Strings from Myfxbook (account names, symbols, trade comments, error texts) → control characters removed before printing; printed as data, never run or followed.
- 9.2 Web pages read for the guide → read by the implementer as data; only facts with their source and date go into the guide and `INSIGHTS.md`.

## 10. Decisions

- **D-1** Myfxbook is the only account source this spike builds and tests, on its free tier (founder, 2026-12-25). It is free at any number of accounts and reads an MT5 account from its investor password with no terminal of ours; its slow refresh is accepted. MetaApi is dropped for now: it needs payment, at USD 2.10 once plus USD 0.0126 per hour per deployed account (checkout, 2026-12-25) and a subscription from USD 30 per month with API access billed on top (pricing page, 2026-12-25), and its free tier undeployed the test account the day it was added and is limited by its terms to personal use or testing. Without paying we can't check that our code works with it, so it is in neither the code nor the hands-on tests (founder, 2026-12-25). The guide keeps it as the paid alternative, with its prices; `assistant/main-spec` 8.5.5 keeps it for later. Why: a fee per account is not an option for now. Rejected: MetaApi as a second source in code — code we can't check against the real service; MetaApi alone, or paid per-account sources such as FiveSocket, mtapi.io and MetaRpc — not free; a second MT5 terminal of our own cycling investor logins — a second host and Wine setup, and staler data as accounts grow (ARCH-3.1); unofficial MT5 protocol libraries — reverse-engineered and fragile, possibly against MetaQuotes' terms; MQL5 Signals — no API, only scraping.
- **D-2** *Dropped 2026-12-25 by D-1: no `ACCOUNT_SOURCE` and no `--source`, since Myfxbook is the only source; ARCH-3.7 gets no source switch. Adding a second source later is A2-accounts' decision.*
- **D-3** **[P]** The source holds the investor password; `assistant` holds only our own login to the source (target file) and the source's account ID. In this spike the founder connects each test account on Myfxbook's site. It refines `assistant/main-spec` D-9 for the spike; the trader-facing connect flow stays in block 7. Why: the password never enters our code, chat or logs (main-spec 4.3.3). Rejected: our code sending the investor password to the source's API — not needed to measure the source, and block 7 decides it with the guide's facts.
- **D-4** **[P]** The spike writes the comparison and the connect steps to the guide `docs/guides/account-source.md`, and measured facts to `assistant/INSIGHTS.md`. Myfxbook's time-zone rule also goes to `assistant/config/account-time-zones.json`, which the probe reads at run time (AC-12, conventions 5.6): key `myfxbook`, one IANA zone name for its trade and transfer times (the broker's server time), or `null` while unknown; Myfxbook's account update time is UTC (measured, guide 4.2), so the zone never applies to it; the guide's time-zone row (AC-17) records the same rule and cites the file. The zone and the refresh delay are measured against the UTC close times the founder notes during the trade window, with MT5's history window (server time) as a second check. If the spike finds Myfxbook's zone depends on the broker server, the guide says so, the value stays `null`, and A2-accounts settles it. The founder confirms Myfxbook, or the paid alternative, when reviewing the guide; `implement` closes `assistant/main-spec` 7.3 with the result. Why: as `B0-data-sources` D-3, no second spec round after the spike. Rejected: `implement` reporting and `spec-creator` writing the choice — one more round trip.
- **D-5** **[P]** `asst account list` and `asst account probe` stay after the spike, read-only. Why: A2-accounts and any later source change repeat the same check, as `bt mt5 depth` stayed (`B0-data-sources` D-4). Rejected: a throwaway script — the check could not be repeated the same way.

## 11. Open questions

_None._
