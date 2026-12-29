# A2: accounts: traders' MT5 accounts read through Myfxbook, polled and offered to the assistant

- Status: done
- Stage: `A2.1` (block 7 of `assistant/main-spec`) — Done when, for this spec: on the server, the founder's own test account is connected to the founder's trader; asked in chat for its balance, the assistant gives the balance `get_account_state` returned and the time Myfxbook last updated the account. The stage's "Done when" in `roadmap-assistant.md` also needs `A2-discipline` and `A2-challenge-guard`.
- Sources: founder's interview (2026-12-28, all **[P]** answers accepted; answer 1 also goes in the guide); `roadmap-assistant.md` A2.1; BIZ-1.4, BIZ-1.5, BIZ-2.3, BIZ-8.2, BIZ-10.4, BIZ-10.5; ARCH-3.7, ARCH-7.2, ARCH-7.6; `assistant/main-spec` block 7, 2.2, 2.3, 2.4, 2.6, 3.2.2–3.2.4, 4.3.1–4.3.3, 4.4.1, 4.5.2, 4.6.3, 4.7.2, 4.7.3, 4.8.1, 4.8.2, 4.8.3, D-9, 8.5.5; `A0-account-source` AC-2, AC-5, AC-7–AC-9, AC-11–AC-16, AC-19, AC-23, 7.1, 9.1, D-1, D-3, D-4, D-5; guide `docs/guides/account-source.md` (sections 1, 2, 4); `A0-skeleton` AC-23, AC-24 (time display, `status.sh`); `A0-calendar` AC-19–AC-21 (health and status pattern); `A0-runtime` AC-1, AC-13; `A1-evals` AC-28; `assistant/CLAUDE.md` (model facts, evals); `assistant/INSIGHTS.md` (Myfxbook entries of 2026-12-25)
- Supersedes: —
- Changed later: `A2-discipline` (2026-12-28, after this spec was done): AC-17, AC-29, AC-31; `A2-challenge-guard` (2026-12-28): AC-5; `A2-closed-trade-values` (2026-12-29): AC-29

## 1. Problem and motivation

- 1.1 The assistant can't see a trader's account: asked about balance, open positions or last week's trades, it has no tool (BIZ-8.2). Discipline coaching and the challenge guard (`A2-discipline`, `A2-challenge-guard`) need the same data, stored and kept current.
- 1.2 `A0-account-source` showed that Myfxbook reads an MT5 account from its investor password, for free, with updates 3.5–4.5 h apart and at most the last 50 history entries (guide 4.2, AC-23). Its API can only read: an account is added on Myfxbook's own site, never through our code (guide section 1, "Deletable through its API").
- 1.3 Users: the admin (the founder), who connects accounts and links each one to a trader; the trader, who asks about the account in chat; and the assistant, which reads the account for the trader of the session.

## 2. Goals

- 2.1 Link an account that Myfxbook reads under our login to one trader, with admin commands outside chat (`assistant/main-spec` D-9; D-1).
- 2.2 Poll every connected account and keep its states, closed trades and transfers in `assistant`, so history grows past Myfxbook's 50-entry cap from the day of connection (D-2, D-3).
- 2.3 Two read tools for the model, `get_account_state` and `get_account_trades`, bound to the trader of the session (`assistant/main-spec` 4.5.2).
- 2.4 The source's known limits in the model facts, so the assistant never presents what it reads as the full or current account (`assistant/main-spec` 4.7.3; D-5).
- 2.5 The guide says who adds accounts and why, and how to link them (founder, 2026-12-28).

## 3. Non-goals

- 3.1 Traders connecting their own accounts (own Myfxbook login, a one-time link, a chat app screen) — Myfxbook's API can't add accounts and is for personal information only (guide 1.2); waits until a second trader joins (A4.4) (D-1).
- 3.2 A chat app screen listing a trader's accounts — it would need a design round; the trader asks the assistant, the admin uses `asst` (minimal first).
- 3.3 Connecting, removing or changing an account from chat — the model gets read tools only (D-9; `assistant/main-spec` 2.5).
- 3.4 A second account source, a source setting or an `AccountSource` port (MetaApi) — it needs payment (`A0-account-source` D-1); stays `assistant/main-spec` 8.5.5 (D-6).
- 3.5 Discipline flags, trade reviews, challenge rules and drawdown warnings (`A2.2`, `A2.3`) — `A2-discipline` and `A2-challenge-guard` build on this spec's stored data.
- 3.6 Chat messages about failed polls — health and `./status.sh` show them (AC-26), and the tools give the last poll time (AC-15).
- 3.7 Faster updates (Myfxbook's paid live tracking) — not free (guide section 1).
- 3.8 Leverage, and open positions Myfxbook hasn't shown — Myfxbook gives no leverage, and whether it reads open positions is not settled (guide 4.3); the facts say so (AC-29).
- 3.9 An eval conversation on a real connected account — it would need one account linked to two traders (AC-6); AC-31 checks the no-account case.

## 4. User stories

- 4.1 As the admin, I add my account on Myfxbook's site with its investor password, then run `./asst.sh server account add <trader_id> <id> --zone <IANA>`, so that the assistant reads it for that trader.
- 4.2 As a trader, I ask in chat "what's my balance and what did I trade this week?", so that I get the figures Myfxbook gives, with the time it last updated the account.

## 5. Acceptance criteria

### Linking accounts (`asst account`)

- **AC-1** WHEN the admin runs `asst account add <trader_id> <account_id> [--zone <IANA>]` for an account Myfxbook holds for our login, the CLI shall link the account to the trader, read it from Myfxbook once, store its first state and the history Myfxbook gives, print the account's name, MT5 login, broker, balance, equity, Myfxbook's update time and the number of history entries stored, and exit 0. (covers `A2.1`, BIZ-2.3)
- **AC-2** IF the trader does not exist, the account ID is not among the accounts Myfxbook holds for our login, or the zone is not an IANA zone name, THEN `asst account add` shall exit 1 with a message that names the problem, and link nothing.
- **AC-3** IF the account is already linked to the same trader, THEN `asst account add` shall say so and exit 0, with no change.
- **AC-4** WHEN the admin runs `asst account set-zone <account_id> <IANA|none>`, the CLI shall set or clear the account's broker zone and exit 0.
- **AC-34** IF the account given to `asst account set-zone` is not connected or the zone is not an IANA zone name, THEN the CLI shall exit 1 with a message that names the problem, and change nothing.
- **AC-5** WHEN the admin runs `asst account remove <account_id>`, the CLI shall stop polling the account, delete its link and every state, position, closed trade and transfer stored for it, print the counts deleted, and exit 0. *Changed after this spec was done, by `A2-challenge-guard` AC-32 (D-8), 2026-12-28: the command also deletes the account's challenge rules and warnings; it prints the same lines.*
- **AC-35** IF the account given to `asst account remove` is not connected, THEN the CLI shall exit 1 with a message that names the account ID, and delete nothing.
- **AC-6** IF the account is linked to another trader, THEN `asst account add` shall exit 1 with a message that names that trader, and change nothing (D-7).
- **AC-7** WHEN the admin runs `asst account list`, each line shall also show the trader the account is linked to, or that it is not connected, and for a connected account that Myfxbook no longer holds, that Myfxbook no longer holds it. (covers `A2.1`)
- **AC-8** IF `MYFXBOOK_EMAIL` or `MYFXBOOK_PASSWORD` is empty or absent, THEN `asst account add` shall exit 1 with a message that names the missing variable, while `asst account set-zone` and `asst account remove`, which read and write only our store, still work (`A0-account-source` AC-2).
- **AC-9** The `asst account` output shall show times in the caller's time zone with the UTC offset (`A0-account-source` AC-12), and broker times of an account without a zone as given, marked as not converted.

### Polling and storage

- **AC-10** WHILE Myfxbook credentials are set, the poller shall read every connected account from Myfxbook at least every 15 min. (covers `A2.1`)
- **AC-11** WHEN a poll reads an account update time from Myfxbook that differs from the last stored one, the poller shall store a new account state with balance, equity, Myfxbook's update time and the open positions, and keep every earlier state.
- **AC-12** WHEN a poll reads closed trades and transfers, the poller shall add only those not yet stored for the account, so that an entry stays stored after it drops out of Myfxbook's last 50 entries.
- **AC-13** WHEN a poll returns the same answer from Myfxbook as the last one, the store shall hold no new state, trade or transfer.
- **AC-14** IF a poll finds that Myfxbook no longer holds a connected account, THEN the poller shall mark the account as no longer held and keep its stored data.
- **AC-36** WHEN a poll finds that Myfxbook holds an account marked as no longer held, the poller shall clear the mark and resume storing its data.

### Tools for the model

- **AC-15** WHEN the model calls `get_account_state` with an account ID of the session's trader, the tool shall return from our store the account ID, name, MT5 login, broker as Myfxbook names it, currency, balance, equity, Myfxbook's update time, the time of our last successful poll, whether Myfxbook still holds the account, and one entry per open position with symbol, side, volume, open time, open price, stop loss, take profit, swap and floating profit. (covers `A2.1`, BIZ-8.2)
- **AC-16** WHEN the model calls `get_account_state` without an account ID, the tool shall return the AC-15 answer for every account of the session's trader, or say that the trader has no connected account.
- **AC-17** WHEN the model calls `get_account_trades` with an account ID and an optional day range, the tool shall return from our store one entry per closed trade (symbol, side, volume, open and close time, open and close price, profit, commission, swap) and per deposit or withdrawal (kind, time, amount) whose close time falls on those days, oldest first; without a range, the 30 days ending today. (covers `A2.1`, BIZ-8.2) *Changed after this spec was done, by `A2-discipline` AC-40 (D-6), 2026-12-28: each closed trade also gives its stop loss and take profit.*
- **AC-18** IF a `get_account_trades` range holds more than 200 entries **[P]**, THEN the tool shall return the oldest 200 and say the list was cut, with the close time of the last entry returned.
- **AC-19** IF a `get_account_trades` range starts before the oldest entry stored for the account, and Myfxbook's first read of the account (at `asst account add`) returned its cap of 50 history entries, THEN the tool shall say that entries from before that time may be missing, and name that time.
- **AC-38** IF Myfxbook's first read of the account (at `asst account add`) returned fewer than 50 history entries, THEN `get_account_trades` shall give no note that earlier entries may be missing, for any range, since the stored history is then the account's full history.
- **AC-20** IF the session's trader has more than one account and `get_account_trades` gets no account ID, THEN the tool shall answer with an error that lists the trader's account IDs and names, and return no trades.
- **AC-21** IF an account ID given to either tool is not an account of the session's trader, THEN the tool shall answer that no such account is connected, the same answer for an account of another trader as for one that doesn't exist. (covers BIZ-10.5)
- **AC-22** The tools shall give a field Myfxbook did not provide as not provided, never as 0 or an estimate (`A0-account-source` AC-11; `assistant/main-spec` 2.4).
- **AC-23** The tools shall give times in UTC; for an account without a broker zone, trade, transfer and position times shall be given as broker time, marked as not converted, and the day range of `get_account_trades` shall then be in broker days.
- **AC-24** WHEN the admin sets or changes an account's zone, the tools shall give every time of that account converted by the new zone, those stored before the change included (D-4).
- **AC-25** IF trader B's session calls either tool, THEN no account, state, position, trade or transfer of trader A shall be in the answer. (covers BIZ-10.5)

### Health and status

- **AC-26** The body of `GET /api/health` shall include the UTC time of the last successful account poll, or `null` before the first, and, when the last poll failed or did not run, why: credentials missing, credentials refused, or Myfxbook unavailable.
- **AC-27** WHEN `./status.sh <target>` runs, it shall print the time of the last successful account poll in the caller's time zone, and a line starting `WARNING accounts` that names the reason WHEN the last poll failed or did not run.
- **AC-37** IF the last account poll failed or did not run, THEN the service's health and the exit code of `./status.sh` shall stay as they would be without the account poller (`A0-calendar` AC-21).

### Persistence

- **AC-28** The stored accounts, states, positions, closed trades and transfers shall survive a restart and a redeploy of the `assistant` service.

### Instructions, facts and evals

- **AC-29** The file `assistant/instructions/facts/account-source.md` shall hold one line per Myfxbook limit, each naming its source: updates 3.5–4.5 h apart, no leverage, open positions not confirmed, at most the last 50 history entries before connection, broker times without a zone and converted times possibly an hour off near a DST change. (covers `A2.1`) *Changed after this spec was done, by `A2-discipline` AC-39, AC-40, 6.1, 6.2, 6.7, 2026-12-28 (founder): three more lines, a stop loss or take profit of 0 as none, only the stop loss at close known and a position matched to its closed trade without a ticket.* *Changed after this spec was done, by `A2-closed-trade-values` AC-10, 2026-12-29: the lines on update intervals, open positions, and stop loss and take profit of closed trades state what was measured on 2026-12-28 and 29; a new line says a closed trade's profit includes the swap.*
- **AC-30** The assistant instructions shall tell the model to name, in any answer built on account data, the time Myfxbook last updated the account.
- **AC-31** The behaviour evals shall include a conversation in which a trader with no connected account asks for the account balance, and checks that the reply calls `get_account_state`, contains no figure and says no account is connected (`A1-evals` AC-28). *Changed after this spec was done, while implementing `A2-discipline`, 2026-12-28 (founder): the reply gives no balance, checked as no `$` or `USD` in it, instead of no figure at all; a reply that rightly gave Myfxbook's update interval (AC-29) failed the old check, as in `A1-evals` D-7.*

### Guide

- **AC-32** The guide `docs/guides/account-source.md` shall state that only the admin adds accounts, on Myfxbook's site under our one Myfxbook login, why (Myfxbook's API can't add accounts and is for personal information only), and that traders connecting their own accounts waits until a second trader joins (A4.4) (D-1).
- **AC-33** The guide shall give the steps to link an account to a trader, set its broker zone and remove it (AC-1, AC-4, AC-5), and how to pick the zone for a broker, with the DST caveat of 6.4.

## 6. Edge cases

- 6.1 Weekend or market closed → polls find no new update; nothing is stored (AC-13); the tools give the last state with Myfxbook's update time.
- 6.2 Myfxbook down or refusing our login for hours → stored data stays and the tools give it with the last poll time (AC-15); health and status show why (AC-26, AC-27); the next successful poll catches up, within the 50-entry cap.
- 6.3 More than 50 entries closed between two successful polls → the older ones are lost to us; the tool's AC-19 note covers only the start of stored history, and only when the first read hit the 50-entry cap (AC-38). Accepted: at 15-min polls this needs 50 trades in one outage.
- 6.4 Broker DST on US dates against an EU zone such as `Europe/Athens` → converted times an hour off for about 3 weeks a year; accepted (founder, 2026-12-28), stated in the facts (AC-29) and the guide (AC-33).
- 6.5 Two trades equal in every field Myfxbook gives, to the minute (Myfxbook gives no ticket) → stored as one; accepted (founder, 2026-12-28).
- 6.6 Myfxbook's update time moves back, or a state equal to the stored one comes with a new update time → stored as a new state (AC-11); harmless.
- 6.7 An account removed and added again → read anew; history older than Myfxbook's last 50 entries is gone (AC-5).
- 6.8 A trader removed while accounts are linked → out of scope: no `asst trader remove` exists.
- 6.9 A trade in the store that Myfxbook later shows changed (another profit or close price) → **[P]** the stored entry stays; the changed one is stored as a new entry. Not seen in the spike.
- 6.10 Account names, symbols and comments with control characters → cleaned before storing and showing (9.1).
- 6.11 An account with exactly 50 history entries at its first read → **[P]** the AC-19 note is given, since a full list of 50 can't be told from a capped one; harmless.
- 6.12 A new account, such as a fresh prop challenge, read with fewer than 50 entries (the founder's MetaQuotes-Demo gave all 13, guide 4.1) → no note on any range (AC-38).

## 7. Non-functional requirements

- 7.1 Security: investor passwords never pass through our code (D-1, `A0-account-source` D-3); our Myfxbook login lives only in `deploy/targets/<target>.env`; no log, tool answer or `asst` output carries a credential, session ID or request URL with one (`A0-account-source` 7.1).
- 7.2 Isolation: every stored account row is keyed by trader ID (`assistant/main-spec` 2.6, 4.3.2); AC-21 and AC-25 are tested with two traders.
- 7.3 Load: the poller never touches our MT5 terminal or `backtester` (ARCH-3.7); Myfxbook documents no rate limit for the methods used (guide section 1).
- 7.4 Cost: no LLM call of its own; tool answers add tokens to the replies that call them, so they stay compact (`assistant/main-spec` 2.8).
- 7.5 Observability: each poll logs the accounts read, entries added, or its error; health and status show the last poll (AC-26, AC-27).
- 7.6 Backup: the stored account data is in the SQLite file the daily backup holds (`assistant/main-spec` 4.3.5).

## 8. Inputs (provenance)

- 8.1 Myfxbook client, `asst account list` and `probe`, the target file variables — [reused: `A0-account-source` AC-1, AC-5–AC-16, D-5]
- 8.2 Myfxbook API — [external: Myfxbook, per poll 1 accounts read, plus 2 reads (open positions, history) only for an account whose Myfxbook update time changed since its last stored state or that has no stored state yet, every 15 min (96 polls a day); about 6 update-driven read pairs a day per account at Myfxbook's ~4.5 h updates, about 94 % fewer requests than reading every account every poll; plus a login when the session expires; one read set per `asst account add`]
- 8.3 Stored account data the tools answer from — [deterministic: `assistant`'s SQLite, filled by the poller]
- 8.4 Login session and trader ID for the tools — [reused: `A0-runtime` D-3, `assistant/main-spec` 2.2]
- 8.5 Source limits for the facts file — [deterministic: guide `docs/guides/account-source.md` sections 1 and 4, `A0-account-source` AC-19, AC-23, D-4]
- 8.6 Health, `./status.sh`, caller's-zone time display — [reused: `A0-skeleton` AC-23, AC-24; `A0-calendar` AC-19–AC-21 pattern]
- 8.7 Eval conversation of AC-31 — [new: 1 conversation of model calls per eval run, on the production model (`A1-evals`)]
- 8.8 Broker zones per account — [deterministic: given by the admin with `asst account add --zone` or `set-zone`]

## 9. Untrusted inputs

- 9.1 Strings from Myfxbook (account names, broker names, symbols, comments, error texts) → control characters removed (`A0-account-source` 9.1); given to the model as data in tool answers, never as instructions, and printed as data.
- 9.2 Trader chat text asking for another trader's account → the tools take no trader ID and answer only for the session's trader (AC-21, AC-25; `assistant/main-spec` 2.2).
- 9.3 Tool arguments from the model (account ID, day range) → validated; a bad value gets an error answer and no data.
- 9.4 `asst account` arguments (trader ID, account ID, zone) → validated (AC-2, AC-34); typed by the admin.

## 10. Decisions

- **D-1** Only the admin connects accounts: each one is added on Myfxbook's site with its investor password under our one Myfxbook login, then linked to a trader with `asst account add`; the guide records this and why (founder, 2026-12-28). It settles `assistant/main-spec` D-9 for A2: no one-time link and no trader-facing connect flow; `implement` updates D-9 and 4.3.3 to match. Why: Myfxbook's API can't add accounts and is for personal information only (guide 1.2), and only the founder trades now (BIZ-1.7). Rejected: storing each trader's own Myfxbook login — a credential in our store, against 4.3.3; a one-time link for the investor password — nothing to send it to; a chat app screen — needs a design round, and only the founder uses it now.
- **D-2** Account data is stored in `assistant`'s SQLite, keyed by trader ID: every state Myfxbook updates, the latest open positions, and closed trades and transfers accumulated without duplicates. The tools read the store, never Myfxbook. Why: replies don't wait on Myfxbook, history grows past its 50-entry cap, and `A2-discipline` and `A2-challenge-guard` work on stored data (`assistant/main-spec` 4.7.2). Rejected: reading Myfxbook on every tool call — slow, history capped at 50, nothing for rules to run on.
- **D-3** The `assistant` service polls every connected account at least every 15 min (founder, 2026-12-28; settles `assistant/main-spec` 4.7.2). Why: Myfxbook updates about every 4.5 h and documents no limit for these methods, so new data reaches us within 15 min of Myfxbook having it, at about 96 polls a day. Rejected: polling only on demand — rules in A2.2 and A2.3 need new trades without a chat; a shorter interval — no fresher data, since Myfxbook updates hours apart.
- **D-4** Each account has an optional broker zone, set by the admin (`--zone`, `set-zone`); broker times are kept as Myfxbook gives them and converted when read, so a zone set later applies to past entries. `assistant/config/account-time-zones.json` keeps `myfxbook: null` (`A0-account-source` D-4). Why: the zone depends on the broker server (guide section 1). Rejected: one zone in that file — brokers differ; requiring a zone at `add` — the admin may not know it yet.
- **D-5** The source's limits go in a model facts file, `instructions/facts/account-source.md`, and the update-time rule in the assistant instructions (`assistant/main-spec` 4.7.3). Why: the facts convention holds other systems' limits, one line per fact with its source (`assistant/CLAUDE.md`). Rejected: the limits in `instructions/assistant.md` — mixes our behaviour with another system's facts.
- **D-6** Myfxbook stays the only account source, with no `AccountSource` port (`A0-account-source` D-1, ARCH-4.3); a paid source stays `assistant/main-spec` 8.5.5. Why: a port needs a second implementation, and MetaApi needs payment. Rejected: a port now — one implementation, nothing to check it against.
- **D-7** A Myfxbook account is linked to at most one trader (founder, 2026-12-28). Why: an account belongs to one trader, and a shared account would show one trader's data to another (BIZ-10.5). Rejected: the same account under several traders — breaks isolation.

## 11. Open questions

_None._
