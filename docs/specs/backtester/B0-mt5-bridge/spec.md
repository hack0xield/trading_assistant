# B0: MT5 bridge, broker profile and broker facts

- Status: done
- Stage: `B0.3`, `B0.4`, `B0.9` — Done when: "a script on the server logs into a demo account, reads EURUSD bars, places and closes a demo trade; the skeleton deploys to both targets with one command."
- Supersedes: —
- Changed later: `B1-walking-skeleton` (2026-12-07, after this spec was done): D-1 changes AC-26, D-3 changes D-3 in part; each changed item says how.
- Changed later: `B1-mz-e50-core` (2026-12-10, after this spec was done): D-2 changes D-4.
- Changed later: `B3-live-runner` (2026-12-14, after this spec was done): AC-1, AC-5

## 1. Problem and motivation

- 1.1 The terminal runs logged in under Wine (`B0-mt5-terminal`), but Linux-side code cannot reach it: the `MetaTrader5` package is Windows-only (ARCH-3.5). Every later block (history sync, live runs, the MCP tools of B0.6) needs one way in.
- 1.2 Server time zone, symbol suffixes and demo expiry differ per broker (BTS-1.28). The only broker today is `MetaQuotes-Demo` (founder, 2026-12-06), but a broker change must be a settings change, and every run must say which broker it ran on (D-3).
- 1.3 The admin (the founder) needs one command that proves the path works end to end: account, bars, ticks, a demo order opened and closed.

## 2. Goals

- 2.1 A bridge server in the `mt5` container, in Wine Python, that offers a fixed list of operations over JSON and HTTP on the compose network (D-1, D-2).
- 2.2 A Linux-side bridge client in `adapters/mt5` that converts server times to UTC and plain symbols to broker names through the broker profile. This starts `B1.2` and `B1.3`; `B1-market-data` owns them (`backtester/main-spec` 1.2).
- 2.3 The broker profile *(new term)*: one file per broker with its server time rule, symbol names and demo expiry rule (D-3, D-4). The first is `brokers/metaquotes-demo.json`.
- 2.4 `bt mt5 smoke` and `bt mt5 info`, run as `docker compose run --rm app bt mt5 <command>` in a new Linux-side `backtester` image on the compose network (D-6).
- 2.5 The B0.9 facts about `MetaQuotes-Demo`, measured by the spike and written to `backtester/INSIGHTS.md` and the broker profile (D-7).

## 3. Non-goals

- 3.1 `B1.2` — storing UTC timestamps in the cache and converting history in bulk belong to `B1-market-data`; this spec builds the one conversion function it will use.
- 3.2 `B1.3` — the symbol map that strategy configs use belongs to `B1-market-data`; the profile's `symbols` is its first content.
- 3.3 `B1.27` — recording the broker profile in each run record belongs to `B1-run-store` (D-3).
- 3.4 `B0.5` — history depth per timeframe belongs to `B0-data-sources`.
- 3.5 `B0.6`, `B0.7` — the MCP tools, `deploy.sh`, the health endpoint, FastAPI in the `app` image and the stop behaviour of the terminal (`backtester/INSIGHTS.md` Open Questions) belong to `B0-deploy-skeleton`.
- 3.6 The stage's "Done when" on the server — the criteria are checked on `local`; the same images run on the server through `B0-deploy-skeleton`, and the stage end checks it there (as `B0-mt5-terminal` 3.3).
- 3.7 Priority of live requests over history and chunked downloads (`backtester/main-spec` 4.2.2) — `B1-market-data` and `B3-live-runner`; here the bridge only serialises calls (D-9).
- 3.8 Pending orders, stop loss and take profit changes, partial close and order history through the bridge — `B3-live-runner` adds operations when live runs need them.
- 3.9 Trading sessions and the daily break as data — `B1-reference-data` (B1.7.1); the spike records only how the break behaves in the DST gap weeks (`backtester/main-spec` 8.1.3).
- 3.10 Several brokers at once — one terminal, one account (ARCH-3.1, 3.2); a broker change swaps the target's credentials and adds a profile.
- 3.11 Authentication on the bridge — it is reachable only on the compose network (AC-6, `deploy-ops` 3.4).

## 4. User stories

- 4.1 As the admin, after starting the stack I run `bt mt5 smoke`, so that I know the terminal, bridge and broker accept a demo order before any live run depends on them.
- 4.2 As the admin, when I move to another broker I add its profile file and change the target's credentials, then run `bt mt5 info`, so that a wrong time rule or a missing symbol shows up before any run uses them.

## 5. Acceptance criteria

### Bridge

- **AC-1** The bridge shall accept only the operations `health`, `account`, `symbols`, `bars`, `ticks`, `positions`, `open` and `close`, and answer any other with `unknown operation: <name>`. (covers `B0.3`) *Changed after this spec was done, by B3-live-runner AC-42 (D-3), 2026-12-14: the list gains the operations live runs need: pending orders, their change and cancel, stop loss and take profit changes, partial close, and reads of orders and deals.*
- **AC-2** The `mt5` service shall publish no port for the bridge; the bridge shall listen on port 8100 **[P]** inside the compose network only. (covers `B0.3`)
- **AC-3** WHEN `health` is requested, the bridge shall answer with whether the terminal is connected to the broker, the account's server and the terminal build, also while the terminal is not connected. (covers `B0.3`)
- **AC-4** WHEN several clients send requests at once, the bridge shall pass them to the `MetaTrader5` package one at a time, with no two calls overlapping in time. (covers `B0.3`)
- **AC-5** IF the account's trade mode is not demo, THEN the bridge shall answer every `open` and `close` request with `not a demo account, no order placed` and send no order to the terminal. (covers `B0.4`) *Changed after this spec was done, by B3-live-runner AC-42 (D-3), 2026-12-14: the refusal covers every operation that places, changes, cancels or closes an order or position, not only `open` and `close`.*
- **AC-6** IF the terminal is not connected to the broker, THEN the bridge shall answer every request except `health` with `MT5 not connected`. (covers `B0.3`)
- **AC-7** IF a `bars` or `ticks` request would return more than 100,000 bars or 1,000,000 ticks, THEN the bridge shall return no rows and answer `too many rows: <n> > <limit>, split the range`. (covers `B0.3`)
- **AC-8** IF a symbol is unknown to the terminal, THEN the bridge shall answer `unknown symbol: <name>`. (covers `B0.4`)
- **AC-9** WHEN `bars` or `ticks` is requested for a known symbol that is not in Market Watch, the bridge shall add it to Market Watch and return its data. (covers `B0.4`)
- **AC-10** IF the package's `initialize()` fails, or `terminal_info()` returns nothing, for 60 s **[P]** without a break, THEN the bridge shall exit with a non-zero code, so the supervisor restarts it (`deploy-ops` 2.2). A terminal that runs but is not connected to the broker is AC-6, not this. (covers `B0.3`)
- **AC-11** The bridge shall write one JSON line per request to the container log, with the operation, its duration in ms and its result (`ok` or the error text), and never the value of `MT5_PASSWORD`. (covers `B0.3`)

### Client and broker profile

- **AC-12** WHEN the client returns bars of M1, M5, M15, M30, H1, H4 or D1, each bar shall carry its open time in UTC, open, high, low, close, tick volume and spread in points, ordered by open time. (covers `B0.4`)
- **AC-13** WHEN the client returns ticks, each tick shall carry its time in UTC to the millisecond, bid and ask, ordered by time. (covers `B0.4`)
- **AC-14** The client shall convert every server time to UTC by the `server_time` rule of the broker profile whose `mt5_server` equals the account's server. (covers `B0.9`)
- **AC-15** WHEN a `bt mt5` command takes a plain symbol (`EURUSD`), the client shall send the bridge the broker name from the profile's `symbols` map. (covers `B0.9`, `BTS-1.28`)
- **AC-16** IF no broker profile's `mt5_server` equals the account's server, THEN every `bt mt5` command shall exit 1 with `no broker profile for server <server>`. (covers `B0.9`)
- **AC-17** IF a broker profile file fails its schema, names an unknown time zone, or has the same `mt5_server` as another profile, THEN every `bt mt5` command shall exit 1 with a message naming the file and the field. (covers `B0.9`)
- **AC-18** IF the bridge does not accept a connection within 10 s, THEN the `bt mt5` command shall exit 1 with `MT5 bridge unavailable at mt5:8100`. (covers `B0.3`)
- **AC-19** IF a bridge request gets no answer within its timeout (60 s for `bars` and `ticks`, 30 s for `open` and `close`, 10 s for the rest) **[P]**, THEN the `bt mt5` command shall exit 1 with `MT5 bridge timeout: <operation> after <n> s`. (covers `B0.3`)

### `bt mt5 smoke`

- **AC-20** WHEN `docker compose run --rm app bt mt5 smoke [--symbol EURUSD]` runs while the `mt5` service is healthy and the symbol's market is open (AC-31), `bt mt5 smoke` shall read the account, the M1 bars of the last 3 days **[P]** (printing the newest 10) and the ticks of the last 60 s (printing their count), open a market buy of the symbol's minimum volume, close that position, print one line per step, and exit 0. (covers `B0.3`, `B0.4`)
- **AC-21** The order `bt mt5 smoke` opens shall carry magic number `990001` and comment `bt-smoke`. (covers `B0.4`)
- **AC-22** WHILE other positions are open on the account, `bt mt5 smoke` shall leave them open and unchanged, and close only the position its own order opened. (covers `B0.4`)
- **AC-23** IF the symbol's market is closed (AC-31) when `bt mt5 smoke` reaches the order step, THEN `bt mt5 smoke` shall print `market closed for <symbol>, no order placed` and exit 1, without sending an order. (covers `B0.4`)
- **AC-24** IF the broker rejects the order, THEN `bt mt5 smoke` shall print `order rejected: <retcode> <comment>` and exit 1. (covers `B0.4`)
- **AC-25** IF closing the smoke position fails 3 times, 2 s apart, THEN `bt mt5 smoke` shall print `position <ticket> left open` and exit 1. (covers `B0.4`)
- **AC-26** The output of `bt mt5 smoke` and `bt mt5 info` shall show times as `YYYY-MM-DD HH:MM:SS Kyiv` in `Europe/Kyiv` time (`backtester/main-spec` D-12). (covers `B0.4`) *Changed after this spec was done, by `B1-walking-skeleton` AC-40 (D-1), 2026-12-07: `bt mt5 smoke` and `bt mt5 info` show times in the person's local time zone with the UTC offset (`YYYY-MM-DD HH:MM[:SS] ±HH:MM`) instead of Kyiv.*

### `bt mt5 info` and the B0.9 facts

- **AC-27** WHEN `bt mt5 info` runs, it shall print the account's login, server, trade mode, leverage and currency, the broker profile's id, and for each plain symbol in the profile its broker name and whether the terminal knows it, and exit 0 if every name is known. (covers `B0.9`, `BTS-1.28`)
- **AC-28** WHILE the market of the profile's first symbol is open (AC-31), IF the offset measured from its last tick (server time minus the container's UTC clock, rounded to 30 min) differs from the offset the profile's rule gives for now, THEN `bt mt5 info` shall print `server time rule mismatch: measured <m>, profile <p>` and exit 1. (covers `B0.9`)
- **AC-29** The file `backtester/INSIGHTS.md` shall hold entries for `MetaQuotes-Demo` stating, each with how it was measured or its source: the server time rule including DST, whether the daily break follows server or Kyiv midnight in the weeks US and EU DST differ (`backtester/main-spec` 8.1.3), the broker names of EURUSD, GBPUSD and XAUUSD, the demo expiry rule, and whether the demo account is netting or hedging. (covers `B0.9`, `BTS-1.28`)
- **AC-30** The broker profile `brokers/metaquotes-demo.json` shall hold the server time rule, the symbol names and the demo expiry rule that the AC-29 entries state. (covers `B0.9`, `BTS-1.28`)

### Market open, empty data, netting and the terminal gate

- **AC-31** WHEN `bt mt5 smoke` or `bt mt5 info` checks whether a symbol's market is open, it shall read the symbol's last-tick time every 5 s **[P]** and treat the market as open only if that time changes within 120 s **[P]** (D-11). (covers `B0.4`, `B0.9`)
- **AC-32** IF the bars or ticks step of `bt mt5 smoke` returns no rows, THEN `bt mt5 smoke` shall print a count of 0 and go on to the next step. (covers `B0.4`)
- **AC-33** IF the account is a netting account and a position on the symbol is open when `bt mt5 smoke` reaches the order step, THEN `bt mt5 smoke` shall print `netting account has an open <symbol> position, no order placed` and exit 1, without sending an order. (covers `B0.4`)
- **AC-34** WHILE the `mt5` supervisor does not report the terminal as running, the bridge shall not call the package's `initialize()` (D-10). (covers `B0.3`)
- **AC-35** WHEN the bridge loses the terminal after `initialize()` succeeded, the bridge shall answer every request except `health` with `MT5 not connected` and shall not call `initialize()` again before it exits (AC-10). (covers `B0.3`)
- **AC-36** The startup config that the `mt5` container writes before each terminal start shall turn on Algo Trading (`[Experts]` `AllowLiveTrading=1`, `Enabled=1`) and keep DLL imports off (`AllowDllImport=0`) (D-12). (covers `B0.4`)

## 6. Edge cases

- 6.1 `bars` or `ticks` for a range with no data (weekend, future, before history) → an empty list, not an error.
- 6.2 `from` after `to` → `from is after to`, no request to the terminal.
- 6.3 A server time that falls on a DST change of the profile's zone → markets are closed then; a repeated local time takes its first occurrence, a skipped one is shifted forward by the gap **[P]**.
- 6.4 The broker name carries a suffix (`EURUSD.r`) → only the profile's `symbols` changes (AC-15).
- 6.5 The terminal reconnects while a request runs → that request fails with `MT5 not connected` or its timeout; the next one works once connected.
- 6.6 A tick with no ask (or no bid) → returned as is; `smoke` prints only the tick count and does not check prices. No ticks (weekend, quiet market) → a count of 0 (AC-32).
- 6.7 The market is open but the symbol's trading is disabled or the account cannot trade → the broker's rejection (AC-24).
- 6.8 `smoke` is interrupted after the order step → the position stays open with magic `990001`; the next `smoke` does not close it (AC-22), the admin closes it by hand.
- 6.9 The account is changed to another broker without a profile → AC-16, before any request beyond `account`.
- 6.10 A netting account → the smoke buy would merge into an open position on the symbol and change it (against AC-22), so `smoke` refuses (AC-33); with no such position it trades as on a hedging account.
- 6.11 The terminal process is down or restarting → the bridge is not listening (D-10), so clients get `MT5 bridge unavailable at mt5:8100` (AC-18), not `MT5 not connected`.
- 6.12 A thin moment with no tick for 120 s (XAUUSD in its daily break) → counted as closed (AC-31); `smoke` exits 1 by AC-23 and `info` skips the AC-28 check.
- 6.13 A position open on a non-demo account → the bridge refuses to close it (AC-5); it is closed by hand in the terminal. A non-demo login is already a fault (`B0-mt5-terminal` AC-4).
- 6.14 Algo Trading is turned off by hand in the terminal (VNC) → orders fail with retcode 10027 `AutoTrading disabled by client` (AC-24) until the next terminal start writes the startup config again (AC-36).

## 7. Non-functional requirements

- 7.1 Security: the bridge is never published (AC-2) and opens or closes orders only on a demo account (AC-5, ARCH-7.2). Algo Trading is on in the terminal (D-12), so that check is the guard against real orders; DLL imports stay off (AC-36). No log line, error text or command output holds the password (AC-11). `agents` never reaches the bridge: it is outside the `backtester` compose project and uses only the REST API (ARCH-1.6).
- 7.2 Reliability: the bridge runs under the `mt5` container's supervisor, which restarts it (AC-10, `deploy-ops` 3.2), and never starts a terminal itself (AC-34, ARCH-3.1). `mt5-check` keeps reading the account through `probe.py`, so the health check does not depend on the bridge (D-8).
- 7.3 Observability: bridge request lines (AC-11) and bridge start and exit messages go to the `mt5` container's stdout.
- 7.4 Performance: the largest M1 `bars` request the terminal serves (at most 100,000 bars, the AC-7 limit) answers within 10 s on `local`; its bar count and time, and the time of the largest `ticks` request served (at most 1,000,000 ticks), go in `backtester/INSIGHTS.md` (founder, 2026-12-06: the terminal holds fewer M1 bars than 100,000, and a range before its first bar returns nothing).

## 8. Inputs (provenance)

- 8.1 The `mt5` image, Wine Python and the `MetaTrader5` package — [reused: `B0-mt5-terminal` D-1, D-4]
- 8.2 Demo login, password and server — [reused: `B0-mt5-terminal` 8.1]
- 8.3 Broker profile files — [deterministic: `backtester/brokers/*.json`]
- 8.4 Account, symbols, bars, ticks, positions and orders — [external: the MT5 terminal through the bridge; `smoke` makes about 8 calls, `info` about 3 plus 1 per profile symbol, per run of the command; plus up to 25 last-tick reads per market-open check (AC-31)]
- 8.5 The container's UTC clock for AC-28 — [deterministic: host clock synced, `deploy-ops` 2.7]
- 8.6 History for the spike's time rule and DST-week checks — [external: the MT5 terminal, a one-off read of about 2 years of H1 and the M1 bars of about 8 DST weeks for 3 symbols, during the spike only] **[P]**
- 8.7 Demo expiry rule — [external: MetaQuotes web pages or support, once during the spike]

## 9. Untrusted inputs

- 9.1 Broker strings: symbol names, account and server names, order comments and rejection texts → printed as one line of plain text with control characters removed (as `mt5-check`); data, never instructions: never run, followed or shown unescaped.
- 9.2 Bridge request arguments from clients on the compose network → validated by the bridge before any terminal call: operation from the allow-list (AC-1), symbol name of at most 32 printable characters, timeframe from the list in AC-12, times as integers, volume positive, ticket an integer; never evaluated.
- 9.3 Broker profile files, written by the founder → validated against their schema at load (AC-17); time zone names checked against the IANA database; never evaluated.
- 9.4 Spike sources (web pages, support answers) → read by the implementer as data; only the facts go into `INSIGHTS.md` and the profile, with their source.

## 10. Decisions

- **D-1** The bridge is our own small JSON-over-HTTP server in Wine Python, using only the standard library and `MetaTrader5`, run by the `mt5` container's supervisor on port 8100 (founder, 2026-12-06). Why: a fixed list of operations (AC-1) is easy to check for safety, and the image already has the Python it needs (`B0-mt5-terminal` D-4). Rejected: `mt5linux` (rpyc) — exposes the whole `MetaTrader5` module, order placement included, with no allow-list, and is barely maintained; FastAPI in Wine Python — more Windows-side dependencies for eight operations.
- **D-2** The bridge stays broker-agnostic: it returns raw server times and takes broker symbol names. The Linux-side client converts times and names through the broker profile, in one place (`backtester/main-spec` 4.6.2, D-8, ARCH-7.6). Why: one copy of the rules, on the side with the tests and the time zone database. Rejected: converting inside the bridge — the Windows side would need the profiles too, and the rules would live in two places.
- **D-3** Broker-specific settings live in a broker profile, one file per broker at `backtester/brokers/<id>.json`, picked by the account's server name. Every run is tied to a concrete broker (founder, 2026-12-06): `B1-run-store` records the profile id and file hash in the run record, so a broker change is a new profile, never a silent change to old runs. B1.27 and the glossary name it. Why: the server time rule, suffixes and expiry change with the broker, and runs on different brokers must stay apart. Rejected: settings in the target's `.env` file — runs could not name them, and `local` and `server` could drift; constants in code — a broker change needs a code change; choosing the profile by an env var — it can disagree with the account actually logged in. *Replaced in part by `B1-walking-skeleton` D-3, 2026-12-07, after this spec was done: `bt run` finds the broker profile through the MT5 account stored in SQLite (login, server, profile id) and checks that the terminal is logged in to that account before any bridge request. The `bt mt5` commands keep the rule above.*
- **D-4** **[P]** The profile's format is: `id`, `mt5_server`, `server_time` `{zone, shift_hours}` (server time = wall time in the IANA `zone` plus `shift_hours`), `symbols` (plain name → broker name), `demo_expiry` `{rule, source}`. Why: covers the usual broker clocks: EET with EU DST (`Europe/Athens`, 0), New York + 7 (`America/New_York`, 7), fixed offsets (`UTC`, n). Rejected: a hand-kept table of offsets per date — must be maintained by hand and breaks silently. *Changed after this spec was done, by B1-mz-e50-core D-2, 2026-12-10: the format gains an optional `daily_close` `{zone, time}`, the broker's daily rollover; `MetaQuotes-Demo` sets `America/New_York`, `17:00`.*
- **D-5** The bridge checks the account's trade mode before every `open` and `close` (AC-5), on top of the core check B3.2 adds (`backtester/main-spec` 4.6.3); close added by the founder, 2026-12-06. Why: it is the last point before the terminal and costs one account read per order; a close is also a deal sent to the broker, and ARCH-7.2 allows orders only on our demo account. Rejected: relying only on the core check — any client of the bridge, such as `smoke`, would bypass it; checking only `open` — a close would still reach a non-demo account; being unable to close there is the safe side, since a non-demo login is already a fault (`B0-mt5-terminal` AC-4).
- **D-6** `bt` runs in a new Linux-side `backtester` image as the `app` service, started with `docker compose run --rm app bt …` on the compose network; `B0-deploy-skeleton` adds FastAPI, health and `deploy.sh` to the same image (founder, 2026-12-06). Why: the bridge port stays unpublished (`deploy-ops` 3.4), and the "Done when" script runs on the server itself. Rejected: publishing the bridge on `127.0.0.1` and running `uv run bt` on the host — breaks 3.4, and on the server it needs uv on the host.
- **D-7** The spike writes the B0.9 facts to `backtester/INSIGHTS.md` and the broker profile, not to this spec's Decisions (founder, 2026-12-06). Why: no extra round trip through `spec-creator` after implementation; the profile is where code reads them. `docs/README.md` 5.6 allows it. Rejected: `implement` reports and `spec-creator` records `D-n` — one more step for facts that live in the profile anyway.
- **D-8** `mt5-check` stays on `probe.py` and does not go through the bridge (founder, 2026-12-06). Why: a bridge bug must not mark a logged-in terminal unhealthy, and the bridge's own failure is handled by its exit (AC-10). `deploy-ops` 2.3 says the same. Rejected: the health check through the bridge — couples two failures into one signal.
- **D-9** The bridge passes calls to `MetaTrader5` one at a time behind one lock (AC-4). Why: the package is not thread-safe, and `app`, `worker` and `live` are separate processes, so a queue in each client would not serialise them. It refines `backtester/main-spec` 4.2.2 and D-8, which put the queue in the client; both now match. Rejected: one queue per client process — calls from different processes would overlap.
- **D-10** The bridge starts through a Linux-side wrapper in the `mt5` container that waits until the supervisor reports the terminal running, then starts the bridge in Wine Python. The bridge calls `initialize()` only in its first 60 s, and after it loses the terminal it exits (AC-10) instead of connecting again (founder, 2026-12-06). Why: `initialize()` starts a terminal when none runs (as `mt5ctl.py` `check` notes), and a second terminal breaks ARCH-3.1. Rejected: retrying `initialize()` without the gate, or reconnecting after a loss — either can start a second terminal while the supervisor restarts the first.
- **D-11** A market is open when the symbol's last-tick time changes within 120 s **[P]** (founder, 2026-12-06: longer than the 30 s first proposed, for thin moments). Why: the `MetaTrader5` package has no session-open flag, and this check uses no clock or time rule, so AC-28 can test the time rule with it. Rejected: the age of the last tick — it needs the server time rule that AC-28 is checking; `order_check()` and its market-closed code — not confirmed to report a closed market; 30 s — a quiet but open market can go that long without a tick.

- **D-12** The startup config that `mt5ctl` writes before every terminal start also turns on Algo Trading: `[Experts]` `AllowLiveTrading=1`, `Enabled=1`, `AllowDllImport=0` (AC-36; founder, 2026-12-06). It extends `B0-mt5-terminal` D-3, which stays valid: the same file, one more section. Why: while Algo Trading is off, the terminal rejects every bridge order with retcode 10027 `AutoTrading disabled by client`; written at every start, the setting survives a reset terminal profile and is the same on both targets. The demo-only check (AC-5, D-5) stays the guard against real orders, and no Expert Advisor needs DLLs. Rejected: turning it on by hand through VNC — lost with the volume and not reproducible on the server; leaving it off — no order step works (AC-20).

## 11. Open questions

_None._
