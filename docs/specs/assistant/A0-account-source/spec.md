# A0: account source spike: read traders' MT5 accounts through Myfxbook or MetaApi

- Status: in progress
- Stage: `A0.4`
- Sources: founder's interview (2026-12-25); `roadmap-assistant.md` A0.4; BIZ-1.4, BIZ-1.5, BIZ-2.3, BIZ-8.2, BIZ-10.4; ARCH-3.1, ARCH-3.7, ARCH-3.8, ARCH-7.2, ARCH-7.6; `assistant/main-spec` block 2, 2.4, 3.2.2, 3.2.3, 4.3.3, 4.7, D-9, 7.3; `B0-data-sources` D-3, D-4 (spike pattern); `A0-skeleton` AC-23, AC-30 (`asst.sh`, time display); MetaApi docs and Myfxbook API pages (read 2026-12-25)
- Supersedes: —

## 1. Problem and motivation

- 1.1 Discipline coaching, the challenge guard, news warnings and account questions in chat (BIZ-5.1–5.4, BIZ-4.3, BIZ-8.2) need each trader's balance, equity, open positions and closed trades. Our server's single MT5 terminal can't log in to traders' accounts without dropping the demo account the live runs trade on (ARCH-3.1–3.4), so a separate read-only source is needed, reached with the investor password (BIZ-1.4, ARCH-3.7).
- 1.2 Before A2 builds on it, the founder needs to know which source reads the data A2 uses, how fresh it is, what it costs and how it holds credentials. The source must be free: a fee per account is not an option for now (founder, 2026-12-25).
- 1.3 The user is the admin (the founder), who connects the test accounts and reads the results. Traders connecting their own accounts comes in A2-accounts (`assistant/main-spec` block 7).

## 2. Goals

- 2.1 Read an MT5 account through its investor password from `assistant`, through Myfxbook first and MetaApi second, picked per target by one setting (D-1, D-2).
- 2.2 `asst account list` and `asst account probe` *(new commands)* that show what the configured source holds, kept for A2-accounts and for any later source change (D-5).
- 2.3 One admin guide, `docs/guides/account-source.md`, that compares the sources and gives the steps to connect an account and switch sources; measured facts in `assistant/INSIGHTS.md`, and the time-zone rule per source in `assistant/config/account-time-zones.json` (D-4).
- 2.4 MetaApi's price per account, one-time and running, so the founder knows what switching costs.

## 3. Non-goals

- 3.1 `A2.1`: connecting accounts from the chat app, storing accounts or account state in SQLite, polling, and the `get_account_state` and `get_trades` tools. These belong to A2-accounts (block 7), which also settles how a trader hands over credentials (`assistant/main-spec` D-9).
- 3.2 `A2.2`, `A2.3`: discipline flags and the challenge guard. The spike only records the freshness they will have to work with.
- 3.3 A second MT5 terminal of our own, logging in to each account in turn. It needs a second host, since only one terminal runs per server (ARCH-3.1), and the founder chose free cloud sources first (D-1). The guide gives it one line as the fallback.
- 3.4 Paid sources other than MetaApi (such as FiveSocket, mtapi.io, MetaRpc): one line each in the guide; no hands-on test.
- 3.5 Buying anything. Both sources are tried on their free tiers only (D-1).
- 3.6 A different source per account: one source per target (D-2).
- 3.7 Placing, changing or closing an order on any account through a source (BIZ-1.5, ARCH-7.2).
- 3.8 Creating, deploying, undeploying or deleting accounts in a source from our code. The founder does it on the source's site, so our code never starts a paid resource (D-3, D-5).

## 4. User stories

- 4.1 As the admin, I add a test account on Myfxbook's site with its investor password, run `./asst.sh server account list`, then `./asst.sh server account probe <id>`, so that I see its balance, positions and trades as the assistant will see them.
- 4.2 As the admin, when I'm ready to pay, I connect the accounts in MetaApi and set `ACCOUNT_SOURCE=metaapi` in the target file, so that the assistant reads them from MetaApi with no code change.

## 5. Acceptance criteria

### Source setting

- **AC-1** The `assistant` target files shall take `ACCOUNT_SOURCE`, whose value is `myfxbook` or `metaapi`, and the credentials of each: `MYFXBOOK_EMAIL` and `MYFXBOOK_PASSWORD` for Myfxbook, `METAAPI_TOKEN` for MetaApi **[P]**. Both `.env.example` files shall list them with empty values, `ACCOUNT_SOURCE=myfxbook` excepted. (covers `A0.4`)
- **AC-2** WHERE `ACCOUNT_SOURCE` is empty or absent, the `assistant` service shall deploy, start and serve the chat as before, and only the `asst account` commands shall refuse to run, with exit 1 and a message that names the setting.
- **AC-3** IF `ACCOUNT_SOURCE` holds a value other than `myfxbook` or `metaapi`, THEN every `asst account` command shall exit 1 with a message that names the value and the two allowed ones.
- **AC-4** IF a credential variable of the configured source is empty, THEN every `asst account` command shall exit 1 with a message that names the missing variable, and send no request.

### `asst account list`

- **AC-5** WHEN the admin runs `asst account list`, the CLI shall print one line per MT5 account the configured source holds for our login, with the source's account ID, the MT5 login, the MT5 server and the account name, and exit 0. (covers `A0.4`)
- **AC-6** IF the source holds no account for our login, THEN `asst account list` shall print a line saying so, naming the source, and exit 0.

### `asst account probe`

- **AC-7** WHEN the admin runs `asst account probe <account_id>`, the CLI shall print, from the configured source, the account's currency, leverage, balance and equity, and the time the source last updated the account, and exit 0. (covers `A0.4`)
- **AC-8** WHEN `asst account probe` runs, it shall then print one line per open position, ordered by open time, with symbol, side, volume, open time, open price, stop loss, take profit, swap and floating profit. (covers `A0.4`)
- **AC-9** WHEN `asst account probe` runs with `--from YYYY-MM-DD --to YYYY-MM-DD`, it shall then print one line per closed trade and per deposit or withdrawal whose close time falls on those UTC days, oldest first. A trade line shall carry symbol, side, volume, open and close time, open and close price, profit, commission and swap; a deposit or withdrawal line shall carry its kind, time and amount. Without the options, the range shall be the last 30 UTC days **[P]**. (covers `A0.4`)
- **AC-10** WHEN `asst account probe` runs with `--source myfxbook` or `--source metaapi`, it shall read from that source instead of `ACCOUNT_SOURCE`, so both can be compared on one target.
- **AC-11** IF the source does not give a field of AC-7–AC-9, THEN `asst account probe` shall show that field as not provided, never as 0 or as an estimate (`assistant/main-spec` 2.4).
- **AC-12** The output of `asst account probe` and `asst account list` shall show times in the caller's time zone with the UTC offset, as `./status.sh` does (`A0-skeleton` AC-23, ARCH-7.6), and money in the account currency with 2 decimals. IF a source gives a time without its zone, THEN the probe shall convert it by the zone `assistant/config/account-time-zones.json` holds for that source (D-4), and where that value is `null`, show the time as the source gave it, marked as not converted.
- **AC-13** IF the source refuses our credentials, THEN `asst account` shall exit 1 with a message that names the source and says the credentials were refused.
- **AC-14** IF the source does not know the account ID, or the account is not connected or not deployed in the source, THEN `asst account probe` shall exit 1 with a message that names the account ID and the source's state of it.
- **AC-15** IF the source does not answer within 30 s **[P]**, THEN `asst account` shall exit 1 with a message that names the source as unavailable.
- **AC-16** The `asst account` commands shall send only read requests to the source: no order, no change to any account and no account creation, deployment or deletion in the source (D-3, D-5). (covers `A0.4`)

### Guide and facts

- **AC-17** The guide `docs/guides/account-source.md` shall have a comparison table with one column each for Myfxbook and MetaApi and one row each for: works with the investor password alone; each field of AC-7–AC-9 given or not; refresh delay measured (AC-19); oldest closed trade returned; time zone of its times, as the IANA zone name `assistant/config/account-time-zones.json` holds for it, or that it depends on the broker server (D-4); rate limits, documented and met; free tier limits (what works without a payment method); price per account, one-time and running, with the date it was read; how it holds the investor password (encrypted or not, deletable through its API, where it is hosted); and what its terms say about adding other people's accounts to one login. (covers `A0.4`)
- **AC-18** The guide shall give the steps to connect an MT5 account in each source with its investor password, to find its ID with `asst account list`, and to switch a target's source with `ACCOUNT_SOURCE` (D-2). (covers `A0.4`)
- **AC-19** The file `assistant/INSIGHTS.md` shall hold, per source, with its date and the target it was measured on, the refresh delay: for at least 3 trades **[P]** closed by hand on the second test account (6.1), the time from the close to the first `asst account probe` run on that target that shows it. (covers `A0.4`)
- **AC-20** The guide shall state, for each of the two test accounts (8.5) and each source, whether `asst account probe` read every field of AC-7–AC-9 from the investor password alone, and for each field it could not read, what the source returned instead. (covers `A0.4`)
- **AC-21** IF Myfxbook cannot read balance, equity, open positions or closed trades of a test account from its investor password, THEN the guide shall say so and name MetaApi as the default `ACCOUNT_SOURCE` until the founder decides otherwise (D-1).
- **AC-22** The guide shall list, one line each, the options not tried hands-on: the self-hosted second terminal (3.3), FiveSocket, mtapi.io and MetaRpc with their price as read, the unofficial MT5 protocol libraries and MQL5 Signals, each with why it was not chosen (D-1).

## 6. Edge cases

- 6.1 Measuring the refresh delay on MetaQuotes-Demo would need a trade opened by hand on the account the live runs trade on, which on a netting account merges with their positions (ARCH-3.8) → on MetaQuotes-Demo the spike only reads what the live runs left; trades for AC-19 are opened and closed by hand on the second test account only.
- 6.2 Weekend or market closed → the probe still reads the last state; the source's update time (AC-7) shows how old it is.
- 6.3 Myfxbook refreshes on its own schedule, possibly minutes apart → accepted (founder, 2026-12-25); AC-19 measures it and AC-7 shows the update time on every probe.
- 6.4 Wrong investor password, or a broker server the source does not know → the source's account state shows it, and the probe exits 1 by AC-14; the guide records what each source shows for it.
- 6.5 MetaApi without a payment method: one account at a time → the spike connects one account at a time there; switching needs the founder to remove one and add the other on MetaApi's site.
- 6.6 A closed trade split into several deals (partial closes) → printed as the source reports it; the guide notes whether each source joins deals into trades.
- 6.7 A trade comment or account name with control characters → cleaned before printing (9.1).
- 6.8 The Myfxbook session expires between commands → the command logs in again; the guide records the login limits found.
- 6.9 `assistant/config/account-time-zones.json` missing, or its value for the source neither `null` nor a known IANA zone name → **[P]** `asst account probe` exits 1 with a message that names the file and what is wrong with it.

## 7. Non-functional requirements

- 7.1 Security: the investor passwords never pass through our code; they are entered on the source's site (D-3). Our source credentials live only in `deploy/targets/<target>.env` (ARCH-2.4). No command or log prints a credential, a session ID or a request URL that carries one.
- 7.2 Load: the spike never touches our MT5 terminal or the bridge (`docs/README.md` 9.3). Each `asst account` command sends a handful of requests and keeps within the source's documented rate limits.
- 7.3 Cost: free tiers only (D-1); nothing in our code can start a billed resource (AC-16).

## 8. Inputs (provenance)

- 8.1 `asst` CLI, `./asst.sh <target>`, target files and the caller's-zone time display — [reused: `A0-skeleton` AC-23, AC-30, AC-32]
- 8.2 Myfxbook API — [external: Myfxbook, per command 1 login plus at most 3 reads **[P]**; a few dozen commands during the spike, mostly for AC-19]
- 8.3 MetaApi API — [external: MetaApi, per command a few reads on the one account it runs without a payment method **[P]**; a few dozen commands during the spike]
- 8.4 Price, terms, credential handling and rate limits of the sources and of the options in AC-22 — [external: their web pages, read once during the spike]
- 8.5 Test accounts — [external: MetaQuotes-Demo through its investor password, and a second test account on another MT5 server: ask the founder for it when the spike starts; both connected by the founder on the source's site (D-3)]
- 8.6 Time-zone rule per source — [deterministic: `assistant/config/account-time-zones.json`, filled in by the spike (D-4)]

No LLM calls.

## 9. Untrusted inputs

- 9.1 Strings from a source (account names, symbols, trade comments, error texts) → control characters removed before printing; printed as data, never run or followed.
- 9.2 Web pages read for the guide → read by the implementer as data; only facts with their source and date go into the guide and `INSIGHTS.md`.

## 10. Decisions

- **D-1** Myfxbook is the first account source and MetaApi the second, both on free tiers (founder, 2026-12-25). Myfxbook is free at any number of accounts. MetaApi charges per account: USD 2.10 once plus USD 0.0126 per hour while deployed (checkout, 2026-12-25). The spike runs one account there without a payment method. The founder switches to it when ready to pay. Slow refresh is accepted. Why: a fee per account is not an option for now, and Myfxbook reads an MT5 account from its investor password with no terminal of ours. Rejected: paid per-account sources such as FiveSocket, mtapi.io and MetaRpc — not free; MetaApi alone — a fee per account from the first one; a second MT5 terminal of our own cycling investor logins — a second host and Wine setup, and staler data as accounts grow (ARCH-3.1); unofficial MT5 protocol libraries — reverse-engineered and fragile, possibly against MetaQuotes' terms; MQL5 Signals — no API, only scraping.
- **D-2** The source is picked per target by `ACCOUNT_SOURCE` (`myfxbook` or `metaapi`), and our code reads the same account fields whichever is set (founder, 2026-12-25). `implement` adds this to ARCH-3.7 (conventions 5.3). Why: start free on Myfxbook, switch to MetaApi without a code change. Rejected: hard-wiring one source — a switch would mean new code; **[P]** a source per account — no need while one source holds every account; A2-accounts can add it.
- **D-3** **[P]** The source holds the investor password; `assistant` holds only our own login to the source (target file) and the source's account ID. In this spike the founder connects each test account on the source's own site. It refines `assistant/main-spec` D-9 for the spike; the trader-facing connect flow stays in block 7. Why: the password never enters our code, chat or logs (main-spec 4.3.3). Rejected: our code sending the investor password to the source's API — not needed to measure the sources, and block 7 decides it with the guide's facts.
- **D-4** **[P]** The spike writes the comparison, the connect steps and the switch to the guide `docs/guides/account-source.md`, and measured facts to `assistant/INSIGHTS.md`. The time-zone rule per source also goes to `assistant/config/account-time-zones.json`, which the probe reads at run time (AC-12, conventions 5.6): one IANA zone name per source, keys `myfxbook` and `metaapi`, or `null` while unknown; the guide's time-zone row (AC-17) records the same rule and cites the file. If the spike finds a source's zone depends on the broker server, the guide says so, the value stays `null`, and A2-accounts settles it. The founder confirms the default source when reviewing the guide; `implement` closes `assistant/main-spec` 7.3 with the result. Why: as `B0-data-sources` D-3, no second spec round after the spike. Rejected: `implement` reporting and `spec-creator` writing the choice — one more round trip.
- **D-5** **[P]** `asst account list` and `asst account probe` stay after the spike, read-only. Why: A2-accounts and any later source change repeat the same check, as `bt mt5 depth` stayed (`B0-data-sources` D-4). Rejected: a throwaway script — the check could not be repeated the same way.

## 11. Open questions

_None._
